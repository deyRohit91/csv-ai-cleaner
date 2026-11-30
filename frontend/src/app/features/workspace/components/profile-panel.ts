import { DecimalPipe } from '@angular/common';
import { Component, input } from '@angular/core';

import type { DatasetProfile } from '../../../core/models/dataset.model';

@Component({
  selector: 'app-profile-panel',
  imports: [DecimalPipe],
  template: `
    <p class="muted">
      Original file: {{ profile().rows }} rows · {{ profile().columns }} columns ·
      {{ profile().duplicate_rows }} duplicate row(s) ·
      @if (profile().duplicate_columns.length === 0) {
        no duplicate columns
      } @else {
        duplicate columns:
        @for (group of profile().duplicate_columns; track $index) {
          <code>{{ group.join(' = ') }}</code>
        }
      }
    </p>
    <div class="table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th>Column</th>
            <th>Detected type</th>
            <th>Missing</th>
            <th>Unique</th>
            <th>Sample values</th>
          </tr>
        </thead>
        <tbody>
          @for (c of profile().column_profiles; track c.name) {
            <tr>
              <td><strong>{{ c.name }}</strong></td>
              <td>
                {{ c.inferred_type }}
                <span class="muted small">({{ c.type_confidence * 100 | number: '1.0-0' }}%)</span>
              </td>
              <td style="min-width: 110px">
                {{ c.null_pct }}%
                <div class="bar"><div class="bar-null" [style.width.%]="c.null_pct"></div></div>
              </td>
              <td>{{ c.unique_count }}</td>
              <td class="wrap-cell muted">{{ c.sample_values.join(', ') }}</td>
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class ProfilePanel {
  readonly profile = input.required<DatasetProfile>();
}