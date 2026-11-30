import { Component, inject, signal } from '@angular/core';

import type { GoldAggregation } from '../../../core/models/analytics.model';
import { WorkspaceStore } from '../workspace.store';

const AGGREGATIONS: GoldAggregation[] = ['count', 'count_distinct', 'sum', 'avg'];

@Component({
  selector: 'app-gold-analytics-panel',
  template: `
    <div class="card-head">
      <h2>DuckDB Gold analytics</h2>
      <span class="spacer"></span>
      <button
        class="btn btn-primary"
        [disabled]="store.isBusy() || !store.isCleaned()"
        (click)="store.buildGoldAnalytics()"
      >
        {{ store.busy() === 'analytics' ? 'Building…' : 'Build / refresh Gold table' }}
      </button>
    </div>
    @if (!store.isCleaned()) {
      <p class="muted">Apply the cleaning plan first to create Silver data for analysis.</p>
    } @else if (store.goldBuild(); as gold) {
      @if (gold.stale) {
        <p class="workflow-hint">
          Gold is based on an older Silver version. Refresh it before running an analysis.
        </p>
      }
      <p class="muted small">
        Gold generation {{ gold.generation }} · based on Silver v{{ gold.source_silver_version }} ·
        {{ gold.row_count }} rows, {{ gold.column_count }} columns
      </p>
      <div class="add-body">
        <label>
          Group by
          <select #group (change)="groupBy.set(group.value || null)">
            <option value="">All rows</option>
            @for (column of gold.columns; track column) {
              <option [value]="column" [selected]="column === groupBy()">{{ column }}</option>
            }
          </select>
        </label>
        <label>
          Aggregation
          <select #agg (change)="setAggregation(agg.value)">
            <option value="count">Count rows / values</option>
            <option value="count_distinct">Count distinct values</option>
            <option value="sum">Sum numeric values</option>
            <option value="avg">Average numeric values</option>
          </select>
        </label>
        <label>
          Column
          <select #metric (change)="column.set(metric.value || null)">
            <option value="">All rows</option>
            @for (column of gold.columns; track column) {
              <option [value]="column" [selected]="column === this.column()">{{ column }}</option>
            }
          </select>
        </label>
        <button
          class="btn"
          [disabled]="store.isBusy() || gold.stale || (aggregation() !== 'count' && !column())"
          (click)="runQuery()"
        >
          {{ store.busy() === 'analytics' ? 'Querying…' : 'Run analysis' }}
        </button>
      </div>
      @if (store.goldQuery(); as result) {
        <div class="table-wrap">
          <table class="grid">
            <thead>
              <tr><th>Group</th><th>Rows</th><th>Values</th><th>Result</th></tr>
            </thead>
            <tbody>
              @for (row of result.rows; track $index) {
                <tr>
                  <td>{{ row['group_value'] ?? 'All rows' }}</td>
                  <td>{{ row['rows'] }}</td>
                  <td>{{ row['values'] }}</td>
                  <td>{{ row['value'] ?? '—' }}</td>
                </tr>
              } @empty {
                <tr><td colspan="4" class="empty">No results.</td></tr>
              }
            </tbody>
          </table>
        </div>
        <p class="muted small">
          Sum and average ignore blank or non-numeric values; Values shows how many were used.
        </p>
      }
    } @else {
      <p class="muted">Build the Gold table to run grouped counts and numeric summaries.</p>
    }
  `,
})
export class GoldAnalyticsPanel {
  protected readonly store = inject(WorkspaceStore);

  protected readonly groupBy = signal<string | null>(null);
  protected readonly column = signal<string | null>(null);
  protected readonly aggregation = signal<GoldAggregation>('count');

  protected setAggregation(value: string): void {
    if (AGGREGATIONS.includes(value as GoldAggregation)) {
      this.aggregation.set(value as GoldAggregation);
    }
  }

  protected async runQuery(): Promise<void> {
    const request = {
      group_by: this.groupBy(),
      column: this.column(),
      aggregation: this.aggregation(),
      limit: 100,
    };
    await this.store.queryGoldAnalytics(request);
  }
}
