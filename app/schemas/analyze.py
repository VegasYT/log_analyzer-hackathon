from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from enum import Enum


class OutputFormat(str, Enum):
    json = "json"
    csv = "csv"
    xlsx = "xlsx"


class LogAnalysisResult(BaseModel):
    """Результат анализа лога для одного лог-файла"""
    file_name: str
    total_lines: int
    problems_found: List[Dict[str, Any]]
    anomalies_found: List[Dict[str, Any]]
    summary: Optional[str] = None


class AnalysisResponse(BaseModel):
    """Ответ содержащий все результаты анализа"""
    results: List[LogAnalysisResult]
    total_files_processed: int
    processing_time_seconds: float

    class Config:
        from_attributes = True
