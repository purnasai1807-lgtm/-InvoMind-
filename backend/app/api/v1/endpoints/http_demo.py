from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

router = APIRouter(prefix="/demo/items", tags=["HTTP Methods Demo"])


class DemoItemInput(BaseModel):
    name: str
    quantity: int


class DemoItemPatch(BaseModel):
    name: str | None = None
    quantity: int | None = None


demo_items: dict[int, dict[str, int | str]] = {
    1: {"id": 1, "name": "Notebook", "quantity": 2},
    2: {"id": 2, "name": "Pen", "quantity": 5},
}


@router.get("", status_code=status.HTTP_200_OK)
async def get_demo_items() -> dict[str, list[dict[str, int | str]]]:
    return {"items": list(demo_items.values())}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_demo_item(item: DemoItemInput) -> dict[str, int | str]:
    if not item.name.strip() or item.quantity < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Name cannot be empty and quantity must be 0 or more",
        )
    new_id = max(demo_items.keys(), default=0) + 1
    created = {"id": new_id, "name": item.name.strip(), "quantity": item.quantity}
    demo_items[new_id] = created
    return created


@router.put("/{item_id}", status_code=status.HTTP_200_OK)
async def replace_demo_item(item_id: int, item: DemoItemInput) -> dict[str, int | str]:
    if item_id not in demo_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Item {item_id} not found",
        )
    if not item.name.strip() or item.quantity < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Name cannot be empty and quantity must be 0 or more",
        )
    updated = {"id": item_id, "name": item.name.strip(), "quantity": item.quantity}
    demo_items[item_id] = updated
    return updated


@router.patch("/{item_id}", status_code=status.HTTP_200_OK)
async def update_demo_item_partially(item_id: int, item: DemoItemPatch) -> dict[str, int | str]:
    if item_id not in demo_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Item {item_id} not found",
        )
    existing = demo_items[item_id]
    if item.name is not None:
        if not item.name.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Name cannot be empty",
            )
        existing["name"] = item.name.strip()
    if item.quantity is not None:
        if item.quantity < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quantity must be 0 or more",
            )
        existing["quantity"] = item.quantity
    return existing


@router.delete("/{item_id}", status_code=status.HTTP_200_OK)
async def delete_demo_item(item_id: int) -> dict[str, int | str]:
    if item_id not in demo_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Item {item_id} not found",
        )
    deleted = demo_items.pop(item_id)
    return {"message": "Item deleted", "deleted_id": deleted["id"]}
