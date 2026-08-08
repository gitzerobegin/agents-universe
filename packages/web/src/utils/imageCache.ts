import { withApi } from '@/utils/basePath'

const DB_NAME = 'agents-universe-image-cache'
const STORE_NAME = 'images'
const DB_VERSION = 1

function openDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME)
      }
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

export async function cacheImage(url: string): Promise<string> {
  try {
    const resp = await fetch(withApi(url), { credentials: 'include' })
    if (!resp.ok) return url
    const blob = await resp.blob()
    const db = await openDB()
    const tx = db.transaction(STORE_NAME, 'readwrite')
    tx.objectStore(STORE_NAME).put(blob, url)
    await new Promise<void>((resolve, reject) => {
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error)
    })
    db.close()
    return URL.createObjectURL(blob)
  } catch {
    return url
  }
}

export async function getCachedImage(url: string): Promise<string | null> {
  try {
    const db = await openDB()
    const tx = db.transaction(STORE_NAME, 'readonly')
    const req = tx.objectStore(STORE_NAME).get(url)
    const blob = await new Promise<Blob | undefined>((resolve, reject) => {
      req.onsuccess = () => resolve(req.result)
      req.onerror = () => reject(req.error)
    })
    db.close()
    if (blob) return URL.createObjectURL(blob)
    return null
  } catch {
    return null
  }
}

export async function cacheImages(urls: string[]): Promise<void> {
  for (const url of urls) {
    await cacheImage(url)
  }
}
