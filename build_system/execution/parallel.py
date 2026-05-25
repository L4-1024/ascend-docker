#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
并行构建模块
负责基于依赖关系的并行构建
"""
import logging
import os
from typing import List, Callable, Dict
from concurrent.futures import ThreadPoolExecutor, as_completed

from build_system.planning.dependencies import topological_sort_with_levels

logger = logging.getLogger(__name__)

def build_parallel_with_dependencies(
    targets: List[str],
    arch: str,
    device: str,
    max_workers: int,
    build_single_image_func: Callable,
    context=None,
    force: bool = False,
    before_level_func: Callable = None,
    prepare_in_build: bool = None,
) -> Dict[str, bool]:
    """基于依赖关系的并行构建"""
    if max_workers <= 0:
        max_workers = min(8, max(1, (os.cpu_count() or 1) * 3 // 2))
    
    logger.info(f"开始基于依赖关系的并行构建 {device} 设备类型的镜像，最大并行数: {max_workers}")
    
    levels = topological_sort_with_levels(targets, context)
    logger.info(f"构建层级划分: {len(levels)} 层")
    for i, level in enumerate(levels):
        logger.info(f"  第 {i+1} 层: {', '.join(level)}")
    
    if prepare_in_build is None:
        prepare_in_build = before_level_func is None

    all_results: Dict[str, bool] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for level_idx, level_targets in enumerate(levels):
            logger.info(f"\n开始构建第 {level_idx + 1}/{len(levels)} 层镜像: {', '.join(level_targets)}")
            if before_level_func is not None:
                before_level_func(level_targets, arch, [device])

            level_results: Dict[str, bool] = {}
            future_to_task = {
                executor.submit(
                    build_single_image_func,
                    target,
                    arch,
                    device,
                    force,
                    prepare_in_build,
                ): target
                for target in level_targets
            }
            
            for future in as_completed(future_to_task):
                task_index = future_to_task[future]
                try:
                    result = future.result()
                    level_results[task_index] = result
                    all_results[task_index] = result
                    if result:
                        logger.info(f"镜像 {task_index} 构建成功")
                    else:
                        logger.error(f"镜像 {task_index} 构建失败")
                except Exception as exc:
                    logger.error(f"镜像 {task_index} 构建时发生异常: {exc}", exc_info=True)
                    level_results[task_index] = False
                    all_results[task_index] = False
            
            if not all(level_results.values()):
                logger.error(f"第 {level_idx + 1} 层构建失败，停止后续构建")
                return all_results
    
    logger.info(f"\n所有镜像构建完成！")
    return all_results
