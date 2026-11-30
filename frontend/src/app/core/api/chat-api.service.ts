import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { ChatMessageDto, ChatResponse } from '../models/ai.model';

@Injectable({ providedIn: 'root' })
export class ChatApi {
  private readonly http = inject(HttpClient);

  send(id: string, message: string) {
    return this.http.post<ChatResponse>(`${API_BASE}/datasets/${id}/chat`, { message });
  }

  history(id: string) {
    return this.http.get<ChatMessageDto[]>(`${API_BASE}/datasets/${id}/chat`);
  }

  clear(id: string) {
    return this.http.delete<void>(`${API_BASE}/datasets/${id}/chat`);
  }
}