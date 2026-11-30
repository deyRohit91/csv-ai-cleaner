import { Component, input } from '@angular/core';

import type { ChangeEntry } from '../../../core/models/report.model';

@Component({
  selector: 'app-change-log',
  template: `
    <div class="table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th class="idx">#</th>
            <th>Step</th>
            <th>Status</th>
            <th>Rows</th>
            <th>Columns</th>
            <th>Cells changed</th>
            <th>What happened</th>
          </tr>
        </thead>
        <tbody>
          @for (e of entries(); track e.step_id) {
            <tr>
              <td class="idx">{{ $index + 1 }}</td>
              <td><code>{{ e.type }}</code></td>
              <td><span class="badge" [attr.data-status]="e.status">{{ e.status }}</span></td>
              <td>{{ e.rows_before }} → {{ e.rows_after }}</td>
              <td>{{ e.cols_before }} → {{ e.cols_after }}</td>
              <td>{{ e.cells_changed }}</td>
              <td class="wrap-cell">{{ e.note }}</td>
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class ChangeLog {
  readonly entries = input.required<ChangeEntry[]>();
}