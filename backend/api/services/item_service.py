from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.item import Item
from models.audit_log import AuditLog
from schemas.item import ItemCreate, ItemUpdate


class ItemService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, data: ItemCreate, created_by: UUID) -> Item:
        item = Item(**data.model_dump(), created_by=created_by)
        self.db.add(item)

        # 감사 로그 기록
        log = AuditLog(
            user_id=created_by,
            item_id=item.id,
            action="CREATE",
            changes={"new": data.model_dump()},
        )
        self.db.add(log)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def get_list(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> List[Item]:
        query = select(Item)
        if status:
            query = query.where(Item.status == status)
        if category:
            query = query.where(Item.category == category)
        query = query.offset(skip).limit(limit).order_by(Item.created_at.desc())
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_by_id(self, item_id: UUID) -> Optional[Item]:
        return await self.db.get(Item, item_id)

    async def update(
        self, item_id: UUID, data: ItemUpdate, updated_by: UUID
    ) -> Item:
        item = await self.db.get(Item, item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")

        old_data = {k: getattr(item, k) for k in data.model_dump(exclude_unset=True)}
        update_data = data.model_dump(exclude_unset=True)

        for key, value in update_data.items():
            setattr(item, key, value)

        log = AuditLog(
            user_id=updated_by,
            item_id=item_id,
            action="UPDATE",
            changes={"old": old_data, "new": update_data},
        )
        self.db.add(log)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete(self, item_id: UUID, deleted_by: UUID) -> None:
        item = await self.db.get(Item, item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")

        log = AuditLog(
            user_id=deleted_by,
            item_id=item_id,
            action="DELETE",
            changes={"deleted": item.title},
        )
        self.db.add(log)
        await self.db.delete(item)
        await self.db.commit()
