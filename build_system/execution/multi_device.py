#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多设备构建模块
负责多设备类型的并发构建和内容复用
"""
import logging
import os
from typing import List, Callable, Dict
from concurrent.futures import ThreadPoolExecutor, as_completed

from build_system.planning.dependencies import classify_images_by_device
from build_system.execution.parallel import build_parallel_with_dependencies

logger = logging.getLogger(__name__)

def build_multi_device_parallel(
    targets: List[str],
    arch: str,
    devices: List[str],
    max_workers: int,
    build_single_image_func: Callable,
    context=None,
    force: bool = False,
    before_level_func: Callable = None,
) -> Dict[str, bool]:
    """多设备类型并发构建"""
    logger.info(f"开始多设备类型并发构建，设备类型: {devices}，最大并行数: {max_workers}")
    
    common_indices, device_specific_indices = classify_images_by_device(targets, devices, context)
    
    logger.info(f"共用镜像: {common_indices}")
    for device_bound in devices:
        logger.info(f"{device_bound}设备专用镜像: {device_specific_indices[device_bound]}")
    
    all_results: Dict[str, bool] = {}
    
    if common_indices:
        logger.info(f"\n开始构建共用镜像: {common_indices}")
        common_results = build_parallel_with_dependencies(
            common_indices,
            arch,
            devices[0],
            max_workers,
            build_single_image_func,
            context,
            force,
            before_level_func,
        )
        all_results.update(common_results)
        
        if not all(common_results.values()):
            logger.error("共用镜像构建失败，停止后续构建")
            return all_results
    
    if max_workers <= 0:
        max_workers = min(8, max(1, os.cpu_count() * 3 // 2))
    if before_level_func is not None:
        before_level_func(
            sorted({index for indices in device_specific_indices.values() for index in indices}),
            arch,
            devices,
        )
    per_device_workers = max(1, min(max_workers, max(2, max_workers - len(devices) + 1)))
    device_futures: Dict = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for device_bound in devices:
            if device_specific_indices[device_bound]:
                logger.info(f"\n开始构建 {device_bound} 设备专用镜像: {device_specific_indices[device_bound]}")
                future = executor.submit(
                    build_parallel_with_dependencies,
                    device_specific_indices[device_bound],
                    arch,
                    device_bound,
                    per_device_workers,
                    build_single_image_func,
                    context,
                    force,
                    None,
                    False,
                )
                device_futures[future] = device_bound
        
        for future in as_completed(device_futures):
            device_bound = device_futures[future]
            try:
                results = future.result()
                device_results = {f"{index}-{device_bound}": result for index, result in results.items()}
                all_results.update(device_results)
                if all(results.values()):
                    logger.info(f"{device_bound} 设备镜像构建成功")
                else:
                    logger.error(f"{device_bound} 设备镜像构建失败")
            except Exception as exc:
                logger.error(f"{device_bound} 设备构建时发生异常: {exc}")
    
    return all_results
