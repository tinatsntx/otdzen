import { StatusChip } from "./status-chip";

export function ConfidencePill({ value }: { value: number }) {
  const percent = Math.round(value * 100);
  const tone =
    percent >= 85 ? "success" : percent >= 65 ? "info" : percent >= 45 ? "warning" : "danger";

  return <StatusChip tone={tone}>{percent}% confidence</StatusChip>;
}
