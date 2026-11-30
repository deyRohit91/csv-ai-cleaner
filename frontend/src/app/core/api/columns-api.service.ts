import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { AppendStep, ColumnSuggestions } from '../models/columns.model';
import type { CleaningPlan } from '../models/plan.model';

@Injectable({ providedIn: 'root' })
export class ColumnsApi {
  private readonly http = inject(HttpClient);

  suggest(id: string) {
    return this.http.post<ColumnSuggestions>(`${API_BASE}/datasets/${id}/columns/suggest`, {});
  }

  add(id: string, steps: AppendStep[], note: string) {
    return this.http.post<CleaningPlan>(`${API_BASE}/datasets/${id}/columns/add`, { steps, note });
  }
}