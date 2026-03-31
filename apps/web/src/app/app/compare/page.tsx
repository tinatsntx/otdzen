import CompareBoard from "@/components/CompareBoard";
import { fetchApiJson } from "@/lib/server-api";
import type { CompareBoardRow } from "@/lib/types";

export const dynamic = "force-dynamic";

async function getCompareBoard() {
  try {
    return (await fetchApiJson<CompareBoardRow[]>("/api/compare-board")) ?? [];
  } catch (error) {
    console.error("Failed to fetch compare board:", error);
    return [];
  }
}

export default async function CompareTablePage() {
  const rows = await getCompareBoard();

  return <CompareBoard rows={rows} />;
}
