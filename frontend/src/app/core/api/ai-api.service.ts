import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { AiPlanResult, AiStatus } from '../models/ai.model';

@Injectable({ providedIn: 'root' })
export class AiApi {
  private readonly http = inject(HttpClient);

  status() {
    return this.http.get<AiStatus>(`${API_BASE}/ai/status`);
  }

  buildPlan(id: string) {
    return this.http.post<AiPlanResult>(`${API_BASE}/datasets/${id}/plan/ai`, {});
  }
}