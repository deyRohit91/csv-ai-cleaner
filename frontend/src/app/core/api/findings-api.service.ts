import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type { FindingsResponse } from '../models/finding.model';

@Injectable({ providedIn: 'root' })
export class FindingsApi {
  private readonly http = inject(HttpClient);

  list(datasetId: string) {
    return this.http.get<FindingsResponse>(`${API_BASE}/datasets/${datasetId}/findings`);
  }
}
