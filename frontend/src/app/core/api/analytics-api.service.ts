import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import type {
  GoldAggregateRequest,
  GoldAggregateResult,
  GoldBuildResult,
} from '../models/analytics.model';
import { API_BASE } from '../config/environment';

@Injectable({ providedIn: 'root' })
export class AnalyticsApi {
  private readonly http = inject(HttpClient);

  status(id: string) {
    return this.http.get<GoldBuildResult | null>(`${API_BASE}/datasets/${id}/analytics`);
  }

  build(id: string) {
    return this.http.post<GoldBuildResult>(`${API_BASE}/datasets/${id}/analytics/build`, {});
  }

  query(id: string, request: GoldAggregateRequest) {
    return this.http.post<GoldAggregateResult>(
      `${API_BASE}/datasets/${id}/analytics/query`,
      request,
    );
  }
}
