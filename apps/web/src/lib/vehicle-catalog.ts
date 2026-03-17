export const CURATED_VEHICLE_MAKES = [
  "Acura",
  "Audi",
  "BMW",
  "Buick",
  "Cadillac",
  "Chevrolet",
  "Chrysler",
  "Dodge",
  "Ford",
  "Genesis",
  "GMC",
  "Honda",
  "Hyundai",
  "Jeep",
  "Kia",
  "Lexus",
  "Mazda",
  "Mercedes-Benz",
  "Nissan",
  "Ram",
  "Subaru",
  "Tesla",
  "Toyota",
  "Volkswagen",
  "Volvo",
] as const;

function normalizeMakeKey(value: string): string {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

export function sanitizeVehicleMakeOptions(options: string[]): string[] {
  const availableKeys = new Set(options.map(normalizeMakeKey));
  const curatedOptions = CURATED_VEHICLE_MAKES.filter((make) => availableKeys.has(normalizeMakeKey(make)));

  return curatedOptions.length > 0 ? [...curatedOptions] : [...CURATED_VEHICLE_MAKES];
}
