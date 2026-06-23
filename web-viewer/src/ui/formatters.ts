export function integer(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

export function mass(value: number): string {
  return `${value.toFixed(3)} kg`;
}

export function percent(value: number): string {
  return `${value.toFixed(3)}%`;
}

export function frequency(value: number): string {
  return `${value.toFixed(6)} Hz`;
}

export function fullPrecision(value: number): string {
  return String(value);
}
