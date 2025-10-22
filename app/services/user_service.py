from sqlalchemy.orm import Session
from app.db.models import User


async def check_user_exists(db: Session, tg_id: int) -> bool:
    """Проверка существования пользователя с данным telegram ID"""
    user = db.query(User).filter(User.tg_id == tg_id).first()
    return user is not None


async def get_user_by_tg_id(db: Session, tg_id: int) -> User | None:
    """Получить пользователя по telegram ID"""
    return db.query(User).filter(User.tg_id == tg_id).first()


async def create_user(db: Session, tg_id: int) -> User:
    """Создать нового пользователя"""
    user = User(tg_id=tg_id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
