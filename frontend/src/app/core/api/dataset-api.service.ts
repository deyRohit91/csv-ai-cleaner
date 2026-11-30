import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

import { API_BASE } from '../config/environment';
import type {
  DataInspectionResult,
  DatasetDetail,
  DatasetOut,
  ManualEditResponse,
} from '../models/dataset.model';

@Injectable({ providedIn: 'root' })
export class DatasetApi {
  private readonly http = inject(HttpClient);

  list() {
    return this.http.get<DatasetOut[]>(`${API_BASE}/datasets`);
  }

  get(id: string) {
    return this.http.get<DatasetDetail>(`${API_BASE}/datasets/${id}`);
  }

  inspect(id: string, expression: string, source: 'raw' | 'after') {
    return this.http.post<DataInspectionResult>(`${API_BASE}/datasets/${id}/inspect`, { expression, source });
  }

  manualEdit(id: string, expression: string) {
    return this.http.post<ManualEditResponse>(`${API_BASE}/datasets/${id}/manual-edit`, { expression });
  }

  upload(file: File) {
    const form = new FormData();
    form.append('file', file);
    return this.http.post<DatasetDetail>(`${API_BASE}/datasets`, form);
  }

  remove(id: string) {
    return this.http.delete<void>(`${API_BASE}/datasets/${id}`);
  }

  downloadUrl(id: string, filename?: string): string {
    const url = `${API_BASE}/datasets/${id}/download`;
    return filename ? `${url}?filename=${encodeURIComponent(filename)}` : url;
  }

  rejectedDownloadUrl(id: string): string {
    return `${API_BASE}/datasets/${id}/rejected-rows/download`;
  }
}