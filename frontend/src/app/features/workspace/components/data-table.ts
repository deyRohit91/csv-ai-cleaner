import { Component, input } from '@angular/core';

import type { DataPage } from '../../../core/models/dataset.model';

@Component({
  selector: 'app-data-table',
  template: `
    <div class="table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th class="idx">#</th>
            @for (c of page().columns; track c) {
              <th>{{ c }}</th>
            }
          </tr>
        </thead>
        <tbody>
          @for (row of page().rows; track $index) {
            <tr>
              <td class="idx">{{ $index + 1 }}</td>
              @for (c of page().columns; track c) {
                <td>
                  @switch (kind(row[c])) {
                    @case ('null') {
                      <span class="null">null</span>
                    }
                    @case ('empty') {
                      <span class="empty">(blank)</span>
                    }
                    @default {
                      {{ row[c] }}
                    }
                  }
                </td>
              }
            </tr>
          }
        </tbody>
      </table>
    </div>
    <p class="muted small table-foot">
      Showing the first {{ page().rows.length }} of {{ page().total_rows }} rows
    </p>
  `,
})
export class DataTable {
  readonly page = input.required<DataPage>();

  protected kind(value: unknown): 'null' | 'empty' | 'value' {
    if (value === null || value === undefined) {
      return 'null';
    }
    return value === '' ? 'empty' : 'value';
  }
}