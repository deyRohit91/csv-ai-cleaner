import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';

import type { PlanVersionInfo } from '../../../core/models/ai.model';
import { WorkspaceStore } from '../workspace.store';

@Component({
  selector: 'app-plan-versions',
  imports: [DatePipe],
  template: `
    <p class="muted small">
      Saved copies of your cleaning plan appear here. Restore one to make it your current plan; other copies stay available.
    </p>
    <ul class="versions">
      @for (v of store.versions(); track v.version) {
        <li class="ver" [class.current]="v.version === store.planVersion()">
          <div>
            <strong>{{ label(v) }}</strong>
            @if (v.version === store.planVersion()) {
              <span class="badge good">Current</span>
            }
            <div class="muted small">{{ v.step_count }} cleaning steps · {{ v.created_at | date: 'MMM d, h:mm a' }}</div>
          </div>
          @if (v.version !== store.planVersion()) {
            <button class="btn" [disabled]="store.isBusy()" (click)="store.restoreVersion(v.version)">
              Restore
            </button>
          }
        </li>
      }
    </ul>
  `,
})
export class PlanVersions {
  protected readonly store = inject(WorkspaceStore);

  protected label(v: PlanVersionInfo): string {
    return v.note || (v.version === 1 ? 'Suggested plan' : 'Saved plan');
  }
}