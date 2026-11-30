import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { RunResult, RunStatus } from '../models/report.model';

@Injectable({ providedIn: 'root' })
export class RunApi {
  private readonly http = inject(HttpClient);

  preview(id: string) {
    return this.http.get<RunResult>(`${API_BASE}/datasets/${id}/preview`);
  }

  apply(id: string) {
    return this.http.post<RunResult>(`${API_BASE}/datasets/${id}/apply`, {});
  }

  submit(id: string) {
    return this.http.post<RunStatus>(`${API_BASE}/datasets/${id}/runs`, {});
  }

  status(id: string, runId: string) {
    return this.http.get<RunStatus>(`${API_BASE}/datasets/${id}/runs/${runId}`);
  }

  active(id: string) {
    return this.http.get<RunStatus | null>(`${API_BASE}/datasets/${id}/runs/active`);
  }
}