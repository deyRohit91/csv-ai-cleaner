import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { TextColumnInfo, TextSource, TextSummary } from '../models/text.model';

@Injectable({ providedIn: 'root' })
export class TextApi {
  private readonly http = inject(HttpClient);

  columns(id: string, source: TextSource = 'after') {
    const params = new HttpParams().set('source', source);
    return this.http.get<TextColumnInfo[]>(`${API_BASE}/datasets/${id}/text/columns`, { params });
  }

  summary(id: string, column: string, source: TextSource = 'after') {
    const params = new HttpParams().set('column', column).set('source', source);
    return this.http.get<TextSummary>(`${API_BASE}/datasets/${id}/text/summary`, { params });
  }
}