// Loads the static files exported by the pipeline into public/data/.

export type Manifest = {
  generated: string;
  seasons: number[];
  delhi: [number, number];
  bbox: [number, number, number, number];
  files: string[];
};

const cache = new Map<string, Promise<unknown>>();

export function dataUrl(path: string): string {
  return `${import.meta.env.BASE_URL}data/${path}`;
}

export function loadJson<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    const request = fetch(dataUrl(path)).then((res) => {
      if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
      return res.json();
    });
    request.catch(() => cache.delete(path));
    cache.set(path, request);
  }
  return cache.get(path) as Promise<T>;
}

export const loadManifest = () => loadJson<Manifest>("manifest.json");

export function loadBinary(path: string): Promise<ArrayBuffer> {
  if (!cache.has(path)) {
    const request = fetch(dataUrl(path)).then((res) => {
      if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
      return res.arrayBuffer();
    });
    request.catch(() => cache.delete(path));
    cache.set(path, request);
  }
  return cache.get(path) as Promise<ArrayBuffer>;
}
