import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { DatasetApi } from '../../core/api/dataset-api.service';
import type { DatasetOut } from '../../core/models/dataset.model';
import { NotificationService } from '../../core/services/notification.service';

@Component({
  selector: 'app-upload-page',
  imports: [RouterLink, DatePipe],
  template: `
    <div class="upload-page">
      <section class="upload-intro">
        <span class="eyebrow">VANTAGE CIRCLE · DATA QUALITY</span>
        <h1>Make your data ready to work.</h1>
        <p class="muted">
          Upload a file to assess its quality first. We only create a cleaning plan when the assessment finds issues.
        </p>
      </section>

      <label
        class="dropzone"
        [class.drag]="dragging()"
        [class.uploading]="uploading()"
        (dragover)="onDragOver($event)"
        (dragleave)="dragging.set(false)"
        (drop)="onDrop($event)"
      >
        <input type="file" accept=".csv,.tsv,.txt" hidden (change)="onFileInput($event)" />
        <span class="upload-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none">
            <path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14.5v3A2.5 2.5 0 0 0 7.5 20h9a2.5 2.5 0 0 0 2.5-2.5v-3" />
          </svg>
        </span>
        @if (uploading()) {
          <strong>Uploading and analysing…</strong>
          <span class="muted">Large files can take a few seconds</span>
        } @else {
          <strong>Drop your CSV file here</strong>
          <span class="dropzone-action">or <span>browse files</span></span>
          <span class="muted small">CSV, TSV or TXT · Up to 500 MB</span>
        }
      </label>

      <section class="card recent">
        <div class="recent-heading">
          <div>
            <h2>Recent files</h2>
            <p class="muted small">Pick up where you left off.</p>
          </div>
          @if (!loadingRecent() && recent().length > 0) {
            <span class="file-count">{{ recent().length }} {{ recent().length === 1 ? 'file' : 'files' }}</span>
          }
        </div>
        @if (loadingRecent()) {
          <p class="recent-empty muted">Loading your files…</p>
        } @else if (recent().length === 0) {
          <p class="recent-empty muted">No files yet. Upload your first dataset to get started.</p>
        } @else {
          <div class="recent-list">
            @for (d of recent(); track d.id) {
              <div class="recent-row">
                <a [routerLink]="['/datasets', d.id]" class="recent-file">
                  <span class="file-icon" aria-hidden="true">CSV</span>
                  <span class="file-details">
                    <strong>{{ d.filename }}</strong>
                    <span class="muted small">
                      {{ d.row_count }} rows · {{ d.col_count }} columns · {{ d.created_at | date: 'medium' }}
                    </span>
                  </span>
                </a>
                @if (d.quality_after) {
                  <span class="quality-summary muted small">
                    Quality <strong>{{ d.quality_before?.score }} → {{ d.quality_after.score }}</strong>
                  </span>
                }
                <span class="badge" [attr.data-status]="d.status">{{ d.status }}</span>
                <button class="btn btn-danger" (click)="remove(d)">Delete</button>
              </div>
            }
          </div>
        }
      </section>
    </div>
  `,
})
export class UploadPage implements OnInit {
  private readonly api = inject(DatasetApi);
  private readonly router = inject(Router);
  private readonly notify = inject(NotificationService);

  protected readonly uploading = signal(false);
  protected readonly dragging = signal(false);
  protected readonly recent = signal<DatasetOut[]>([]);
  protected readonly loadingRecent = signal(true);

  ngOnInit(): void {
    this.refresh();
  }

  private async refresh(): Promise<void> {
    try {
      this.recent.set(await firstValueFrom(this.api.list()));
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.loadingRecent.set(false);
    }
  }

  protected onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  protected onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      this.upload(file);
    }
  }

  protected onFileInput(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) {
      this.upload(file);
    }
    input.value = '';
  }

  private async upload(file: File): Promise<void> {
    if (this.uploading()) {
      return;
    }
    this.uploading.set(true);
    try {
      const dataset = await firstValueFrom(this.api.upload(file));
      await this.router.navigate(['/datasets', dataset.id]);
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.uploading.set(false);
    }
  }

  protected async remove(dataset: DatasetOut): Promise<void> {
    if (!confirm(`Delete "${dataset.filename}"? This removes the raw and cleaned files.`)) {
      return;
    }
    try {
      await firstValueFrom(this.api.remove(dataset.id));
      this.recent.update((list) => list.filter((d) => d.id !== dataset.id));
      this.notify.success('File deleted');
    } catch {
      // the error interceptor already showed a message
    }
  }
}