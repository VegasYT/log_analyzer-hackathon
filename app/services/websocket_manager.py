"""
WebSocket Manager для управления подключениями и рассылки уведомлений о аномалиях
"""
from typing import List, Dict, Any
from fastapi import WebSocket
from datetime import datetime
import json


class ConnectionManager:
    """Менеджер для управления WebSocket подключениями"""

    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        """
        Добавить новое WebSocket подключение

        Args:
            websocket: WebSocket объект
        """
        await websocket.accept()
        self.active_connections.append(websocket)
        print(f"🔌 Новое WebSocket подключение. Всего подключений: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        """
        Удалить WebSocket подключение

        Args:
            websocket: WebSocket объект
        """
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            print(f"🔌 WebSocket отключен. Осталось подключений: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]):
        """
        Отправить сообщение всем подключенным клиентам

        Args:
            message: Словарь с данными для отправки (будет преобразован в JSON)
        """
        if not self.active_connections:
            return

        # Преобразуем в JSON
        message_json = json.dumps(message, ensure_ascii=False, default=str)

        # Список отключенных соединений для очистки
        disconnected = []

        for connection in self.active_connections:
            try:
                await connection.send_text(message_json)
            except Exception as e:
                print(f"❌ Ошибка отправки WebSocket сообщения: {e}")
                disconnected.append(connection)

        # Очищаем отключенные соединения
        for conn in disconnected:
            self.disconnect(conn)

    async def send_anomaly(
        self,
        file_name: str,
        analysis: Dict[str, Any]
    ):
        """
        Отправить уведомление об обнаруженной аномалии

        Args:
            file_name: Имя файла где обнаружена аномалия
            analysis: Результаты анализа аномалии
        """
        # Проверяем это обновление или новая аномалия
        is_update = analysis.get("is_update", False)

        message = {
            "type": "anomaly_update" if is_update else "anomaly",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "file_name": file_name,
            "data": {
                "anomaly_id": analysis.get("anomaly_id"),
                "problem_id": analysis.get("problem_id"),
                "error_line_number": analysis.get("error_line_number"),
                "error_line_content": analysis.get("error_line_content"),
                "warning_file_name": analysis.get("warning_file_name"),
                "warning_line_number": analysis.get("warning_line_number"),
                "warning_line_content": analysis.get("warning_line_content"),
                "severity": analysis.get("severity", "high"),
                "score": round(analysis.get("score", 0.0), 2)
            }
        }

        # Если это обновление - добавляем дополнительные поля
        if is_update:
            message["data"]["old_confidence"] = round(analysis.get("old_confidence", 0.0), 2)
            message["data"]["new_confidence"] = round(analysis.get("new_confidence", 0.0), 2)
            message["data"]["improvement"] = round(analysis.get("improvement", 0.0), 2)
            message["data"]["updates_count"] = analysis.get("updates_count", 0)
            message["data"]["error_id"] = analysis.get("error_id")
            message["data"]["error_timestamp"] = analysis.get("error_timestamp").isoformat() if analysis.get("error_timestamp") else None
            message["data"]["monitoring_since"] = analysis.get("monitoring_since").isoformat() if analysis.get("monitoring_since") else None

        await self.broadcast(message)

    async def send_monitoring_closed(
        self,
        file_name: str,
        error_id: str,
        error_timestamp: datetime,
        final_confidence: float,
        anomaly_id: str,
        problem_id: str
    ):
        """
        Отправить уведомление о закрытии мониторинга ERROR

        Args:
            file_name: Имя файла
            error_id: ID ERROR
            error_timestamp: Timestamp ERROR
            final_confidence: Финальная уверенность
            anomaly_id: Anomaly ID
            problem_id: Problem ID
        """
        message = {
            "type": "monitoring_closed",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "file_name": file_name,
            "data": {
                "error_id": error_id,
                "error_timestamp": error_timestamp.isoformat() if error_timestamp else None,
                "final_confidence": round(final_confidence, 2),
                "anomaly_id": anomaly_id,
                "problem_id": problem_id
            }
        }

        await self.broadcast(message)

    async def send_status(self, status: str, message: str):
        """
        Отправить статусное сообщение

        Args:
            status: Статус (success, error, info)
            message: Текст сообщения
        """
        msg = {
            "type": "status",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "status": status,
            "message": message
        }

        await self.broadcast(msg)


# Глобальный экземпляр менеджера
manager = ConnectionManager()
