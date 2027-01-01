"""Data access repository for User entities."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User, UserRole


def get_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> User | None:
    stmt = select(User).where(func.lower(User.email) == email.strip().lower())
    return db.execute(stmt).scalar_one_or_none()


def list_all(db: Session, role: UserRole | None = None, search: str | None = None) -> list[User]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(User.full_name).like(pattern) | func.lower(User.email).like(pattern)
        )
    stmt = stmt.order_by(User.role, User.full_name)
    return list(db.execute(stmt).scalars().all())


def count_all(db: Session) -> int:
    stmt = select(func.count(User.id))
    return int(db.execute(stmt).scalar_one())


def count_by_role(db: Session) -> dict[str, int]:
    stmt = select(User.role, func.count(User.id)).group_by(User.role)
    rows = db.execute(stmt).all()
    counts = {role.value: 0 for role in UserRole}
    for role, total in rows:
        key = role.value if isinstance(role, UserRole) else str(role)
        counts[key] = int(total)
    return counts


def create(
    db: Session,
    *,
    full_name: str,
    email: str,
    password_hash: str,
    role: UserRole,
) -> User:
    user = User(
        full_name=full_name.strip(),
        email=email.strip().lower(),
        password_hash=password_hash,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update(
    db: Session,
    user: User,
    *,
    full_name: str | None = None,
    email: str | None = None,
    password_hash: str | None = None,
    role: UserRole | None = None,
) -> User:
    if full_name is not None:
        user.full_name = full_name.strip()
    if email is not None:
        user.email = email.strip().lower()
    if password_hash is not None:
        user.password_hash = password_hash
    if role is not None:
        user.role = role
    db.commit()
    db.refresh(user)
    return user


def delete(db: Session, user: User) -> None:
    db.delete(user)
    db.commit()
