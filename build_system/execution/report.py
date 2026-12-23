#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structured build report generation."""
import json
import os
import time
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional
from datetime import datetime


@dataclass
class LayerReport:
    """Report for a single layer build."""
    layer: str
    device: str
    arch: str
    status: str  # "success", "failed", "skipped"
    duration_seconds: float = 0.0
    error_message: str = ""
    image_name: str = ""
    log_file: str = ""


@dataclass
class ArtifactReport:
    """Report for artifact preparation."""
    name: str
    layer: str
    status: str  # "success", "failed", "skipped", "cached"
    duration_seconds: float = 0.0
    error_message: str = ""
    cache_path: str = ""


@dataclass
class BuildReport:
    """Complete build report."""
    start_time: str = ""
    end_time: str = ""
    total_duration_seconds: float = 0.0
    overall_status: str = "unknown"  # "success", "failed", "partial"
    targets: List[str] = field(default_factory=list)
    devices: List[str] = field(default_factory=list)
    arch: str = ""
    layers: List[LayerReport] = field(default_factory=list)
    artifacts: List[ArtifactReport] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "start_time": self.start_time,
            "end_time": self.end_time,
            "total_duration_seconds": self.total_duration_seconds,
            "overall_status": self.overall_status,
            "targets": self.targets,
            "devices": self.devices,
            "arch": self.arch,
            "layers": [asdict(layer) for layer in self.layers],
            "artifacts": [asdict(artifact) for artifact in self.artifacts],
            "errors": self.errors,
        }
    
    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)
    
    def save(self, path: str):
        """Save report to JSON file."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_json())


class BuildReportCollector:
    """Collects build results and generates structured reports."""
    
    def __init__(self, targets: List[str], devices: List[str], arch: str = ""):
        self.report = BuildReport(
            start_time=datetime.now().isoformat(),
            targets=targets,
            devices=devices,
            arch=arch,
        )
        self._start_time = time.time()
    
    def add_layer_result(self, layer: str, device: str, arch: str, 
                         success: bool, duration: float, 
                         image_name: str = "", log_file: str = "",
                         error_message: str = "", skipped: bool = False):
        """Record result for a single layer build."""
        status = "skipped" if skipped else ("success" if success else "failed")
        self.report.layers.append(LayerReport(
            layer=layer,
            device=device,
            arch=arch,
            status=status,
            duration_seconds=duration,
            error_message=error_message,
            image_name=image_name,
            log_file=log_file,
        ))
        if not success and not skipped:
            self.report.errors.append(f"Layer {layer} ({device}/{arch}) failed: {error_message}")
    
    def add_artifact_result(self, name: str, layer: str,
                           success: bool, duration: float,
                           cache_path: str = "", error_message: str = "",
                           cached: bool = False):
        """Record result for artifact preparation."""
        if cached:
            status = "cached"
        elif success:
            status = "success"
        else:
            status = "failed"
        
        self.report.artifacts.append(ArtifactReport(
            name=name,
            layer=layer,
            status=status,
            duration_seconds=duration,
            error_message=error_message,
            cache_path=cache_path,
        ))
    
    def finalize(self) -> BuildReport:
        """Finalize the report and compute overall status."""
        self.report.end_time = datetime.now().isoformat()
        self.report.total_duration_seconds = time.time() - self._start_time
        
        # Determine overall status
        if not self.report.layers:
            self.report.overall_status = "unknown"
        elif all(layer.status == "success" or layer.status == "skipped" 
                 for layer in self.report.layers):
            self.report.overall_status = "success"
        elif all(layer.status == "failed" for layer in self.report.layers):
            self.report.overall_status = "failed"
        else:
            self.report.overall_status = "partial"
        
        return self.report
    
    def save(self, logs_dir: str) -> str:
        """Save report to logs directory and atomically refresh build-report-latest.json."""
        self.finalize()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = os.path.join(logs_dir, f"build-report-{timestamp}.json")
        self.report.save(report_path)
        latest_path = os.path.join(logs_dir, "build-report-latest.json")
        tmp_latest = f"{latest_path}.{os.getpid()}.tmp"
        self.report.save(tmp_latest)
        os.replace(tmp_latest, latest_path)
        return report_path
