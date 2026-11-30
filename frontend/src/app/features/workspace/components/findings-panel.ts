import { Component, inject } from '@angular/core';

import type { Finding } from '../../../core/models/finding.model';
import { WorkspaceStore } from '../workspace.store';

@Component({
  selector: 'app-findings-panel',
  template: `
    @if (store.findingsLoading()) {
      <p class="muted">Checking the file for data issues…</p>
    } @else if (store.findingsFailed()) {
      <div class="note rejected">
        Could not load findings.
        <button class="btn" (click)="store.loadFindings()">Retry</button>
      </div>
    } @else if (store.findings().length === 0) {
      <p class="muted">No issues were detected by the current checks.</p>
    } @else {
      <p class="muted small">
        The assessment above lists detected issue categories. These optional one-click actions are available from supported checks; the proposed plan is beside this panel. Missing values are never filled automatically.
      </p>
      @for (finding of store.findings(); track finding.id) {
        <article class="card">
          <div class="card-head">
            <strong>{{ finding.title }}</strong>
            <span class="badge" [attr.data-severity]="finding.severity">{{ finding.severity }}</span>
          </div>
          <p>{{ finding.description }}</p>
          @if (finding.affected_columns.length > 0) {
            <p class="muted small">Columns: {{ finding.affected_columns.join(', ') }}</p>
          }
          @if (finding.examples.length > 0) {
            <p class="muted small">Examples: {{ finding.examples.join(', ') }}</p>
          }
          @if (finding.suggested_step; as action) {
            <button
              class="btn"
              [disabled]="store.isBusy() || finding.in_plan"
              (click)="addToPlan(finding)"
            >
              {{ finding.in_plan ? 'Already in plan' : 'Add suggested step to plan' }}
            </button>
          } @else {
            <span class="muted small">Needs your decision; no automatic fix is suggested.</span>
          }
        </article>
      }
    }
  `,
})
export class FindingsPanel {
  protected readonly store = inject(WorkspaceStore);

  protected async addToPlan(finding: Finding): Promise<void> {
    const action = finding.suggested_step;
    if (!action) {
      return;
    }
    const added = await this.store.addStepNow(action.type, action.params, action.reason);
    if (added) {
      await this.store.loadFindings();
    }
  }
}
