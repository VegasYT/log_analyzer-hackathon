from sqlalchemy import Column, BigInteger, DateTime, String, Integer, Text, Index, Float
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime, timedelta

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    tg_id = Column(BigInteger, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<User(tg_id={self.tg_id}, created_at={self.created_at})>"


class LogFilePosition(Base):
    """Хранение позиций последнего прочитанного байта для каждого файла"""
    __tablename__ = "log_file_positions"

    id = Column(Integer, primary_key=True, index=True)
    file_name = Column(String(255), unique=True, index=True, nullable=False)
    last_position = Column(BigInteger, default=0)  # позиция в байтах
    last_line_number = Column(Integer, default=0)  # номер последней обработанной строки
    last_log_timestamp = Column(DateTime, nullable=True, index=True)  # timestamp последнего обработанного лога
    last_analyzed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<LogFilePosition(file_name={self.file_name}, position={self.last_position}, line={self.last_line_number})>"


class LogWarning(Base):
    """Хранение WARNING логов за последние 4 часа для контекста анализа ERROR"""
    __tablename__ = "log_warnings"

    id = Column(Integer, primary_key=True, index=True)
    file_name = Column(String(255), index=True, nullable=False)
    timestamp = Column(DateTime, index=True, nullable=True)  # timestamp из лога
    level = Column(String(20), nullable=False)
    component = Column(String(255), nullable=True)
    message = Column(Text, nullable=True)
    line_number = Column(Integer, nullable=False)
    line_content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index('idx_file_timestamp', 'file_name', 'timestamp'),
    )

    def __repr__(self):
        return f"<LogWarning(file={self.file_name}, line={self.line_number})>"


class MonitoredError(Base):
    """
    Мониторинг ERROR для динамического улучшения анализа.
    Каждый ERROR отслеживается в течение 4 часов для поиска последующих WARNING.
    """
    __tablename__ = "monitored_errors"

    id = Column(Integer, primary_key=True, index=True)
    error_id = Column(String(255), unique=True, index=True, nullable=False)  # hash(file_name + line_number + timestamp)

    # Информация об ERROR
    file_name = Column(String(255), index=True, nullable=False)
    error_timestamp = Column(DateTime, index=True, nullable=False)
    error_line_number = Column(Integer, nullable=False)
    error_line_content = Column(Text, nullable=False)

    # Лучший текущий анализ
    best_confidence = Column(Float, nullable=False)
    best_anomaly_id = Column(String(100), nullable=True)
    best_problem_id = Column(String(100), nullable=True)
    best_warning_file_name = Column(String(255), nullable=True)
    best_warning_line_number = Column(Integer, nullable=True)
    best_warning_line_content = Column(Text, nullable=True)
    best_severity = Column(String(20), default="high")

    # Метаданные мониторинга
    first_analyzed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updates_count = Column(Integer, default=0)
    status = Column(String(20), default="monitoring", index=True)  # monitoring, closed
    expires_at = Column(DateTime, index=True, nullable=False)  # error_timestamp + 4 часа

    __table_args__ = (
        Index('idx_status_expires', 'status', 'expires_at'),
    )

    def __repr__(self):
        return f"<MonitoredError(id={self.error_id}, file={self.file_name}, confidence={self.best_confidence:.2f}, status={self.status})>"

    @staticmethod
    def generate_error_id(file_name: str, line_number: int, timestamp: datetime) -> str:
        """Генерирует уникальный ID для ERROR"""
        import hashlib
        data = f"{file_name}:{line_number}:{timestamp.isoformat()}"
        return hashlib.md5(data.encode()).hexdigest()[:16]

    @staticmethod
    def calculate_expires_at(error_timestamp: datetime, hours: int = 4) -> datetime:
        """Вычисляет время истечения мониторинга"""
        return error_timestamp + timedelta(hours=hours)
