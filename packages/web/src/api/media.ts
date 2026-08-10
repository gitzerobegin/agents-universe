import { apiFetch } from './client'
import type { AttachmentRecord } from '@/types'

export const mediaApi = {
  /**
   * Upload a user attachment (image or file) into the conversation's media dir.
   * The server stores it under a generated uuid filename and returns the
   * attachment record to reference from a WS message frame.
   */
  upload: (projectId: string, conversationId: string, file: File): Promise<AttachmentRecord> => {
    const form = new FormData()
    form.append('file', file)
    return apiFetch<AttachmentRecord>(
      `/api/media/${projectId}/${conversationId}`,
      { method: 'POST', body: form },
    )
  },
}
