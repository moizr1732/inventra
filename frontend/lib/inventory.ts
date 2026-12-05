
import type { InventoryItem, PurchaseOrder } from "@/lib/api";

export function isValidInventoryItem(item: InventoryItem): boolean {
  const itemCode = item.item_code?.trim().toLowerCase();
  const itemName = item.item_name?.trim().toLowerCase();

  return (
    item.is_active !== false &&
    Boolean(itemCode) &&
    itemCode !== "string" &&
    Boolean(itemName) &&
    itemName !== "string"
  );
}

export function isValidDemoPurchaseOrder(
  order: PurchaseOrder,
  validInventoryItemIds: ReadonlySet<number>
): boolean {
  const poNumber = order.po_number?.trim();
  const supplierName = order.supplier_name?.trim();

  if (!poNumber || !supplierName) return false;

  if (
    poNumber.toLowerCase() === "string" ||
    supplierName.toLowerCase() === "string"
  ) {
    return false;
  }

  if (/(^|[-_])test($|[-_])/i.test(poNumber)) {
    return false;
  }

  return validInventoryItemIds.has(order.inventory_item_id);
}
