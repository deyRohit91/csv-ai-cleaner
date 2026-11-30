import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { PlanVersionInfo } from '../models/ai.model';
import type { CleaningPlan } from '../models/plan.model';

@Injectable({ providedIn: 'root' })
export class PlanApi {
  private readonly http = inject(HttpClient);

  get(id: string) {
    return this.http.get<CleaningPlan>(`${API_BASE}/datasets/${id}/plan`);
  }

  save(id: string, plan: CleaningPlan, note?: string) {
    const params = note ? new HttpParams().set('note', note) : undefined;
    return this.http.put<CleaningPlan>(`${API_BASE}/datasets/${id}/plan`, plan, { params });
  }

  regenerate(id: string) {
    return this.http.post<CleaningPlan>(`${API_BASE}/datasets/${id}/plan/regenerate`, {});
  }

  versions(id: string) {
    return this.http.get<PlanVersionInfo[]>(`${API_BASE}/datasets/${id}/plan/versions`);
  }

  restore(id: string, version: number) {
    return this.http.post<CleaningPlan>(`${API_BASE}/datasets/${id}/plan/restore/${version}`, {});
  }
}