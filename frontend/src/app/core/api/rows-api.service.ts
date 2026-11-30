import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { RowFilter, RowSource, RowsPage } from '../models/rows.model';

export interface RowsQuery {
  source: RowSource;
  filter: RowFilter;
  column: string | null;
  search: string;
  offset: number;
  limit: number;
}

@Injectable({ providedIn: 'root' })
export class RowsApi {
  private readonly http = inject(HttpClient);

  rows(id: string, q: RowsQuery) {
    let params = new HttpParams()
      .set('source', q.source)
      .set('filter', q.filter)
      .set('offset', q.offset)
      .set('limit', q.limit);
    if (q.column) {
      params = params.set('column', q.column);
    }
    if (q.search) {
      params = params.set('search', q.search);
    }
    return this.http.get<RowsPage>(`${API_BASE}/datasets/${id}/rows`, { params });
  }
}