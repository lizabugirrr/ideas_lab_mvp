// Кошик і список креслень живуть у браузері замовника; ціну завжди рахує сервер.

export function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function save(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* приватний режим або переповнене сховище — працюємо без збереження */
  }
}
