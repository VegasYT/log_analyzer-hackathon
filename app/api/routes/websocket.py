from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.services.websocket_manager import manager

router = APIRouter()


@router.websocket("/ws/anomalies")
async def websocket_anomalies_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint для получения уведомлений о аномалиях в реальном времени

    Подключение: ws://localhost:8000/ws/anomalies

    Формат сообщений:
    {
        "type": "anomaly",
        "timestamp": "2025-10-11T12:34:56.789Z",
        "file_name": "app_server1_log",
        "data": {
            "anomaly_id": "A123",
            "problem_id": "P456",
            "error_line_number": 1523,
            "error_line_content": "...",
            "warning_file_name": "db_server_log",
            "warning_line_number": 1450,
            "warning_line_content": "...",
            "severity": "high",
            "score": 0.87
        }
    }
    """
    await manager.connect(websocket)
    try:
        # Держим соединение открытым
        while True:
            # Ждем сообщения от клиента (для поддержания соединения)
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
