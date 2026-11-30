import { Component, computed, input } from '@angular/core';

import type { QualityScore } from '../../../core/models/dataset.model';

type DimKey = 'completeness' | 'uniqueness' | 'validity' | 'consistency' | 'usability';

@Component({
  selector: 'app-quality-cards',
  template: `
    <div class="card quality">
      <div class="scores">
        <div class="score-card">
          <span class="muted small">Quality before</span>
          <strong class="big">{{ before().score }}</strong>
        </div>
        <div class="arrow">→</div>
        <div class="score-card good">
          <span class="muted small">Quality after</span>
          <strong class="big">{{ after().score }}</strong>
        </div>
        <div class="delta" [attr.data-sign]="delta() >= 0 ? 'up' : 'down'">
          {{ delta() >= 0 ? '+' : '' }}{{ delta() }} points
        </div>
      </div>

      <div class="dims">
        @for (d of dims; track d.key) {
          <div class="dim">
            <div class="dim-top">
              <span>{{ d.label }}</span>
              <span class="muted small">{{ before()[d.key] }} → {{ after()[d.key] }}</span>
            </div>
            <div class="bar"><div class="bar-before" [style.width.%]="before()[d.key]"></div></div>
            <div class="bar"><div class="bar-after" [style.width.%]="after()[d.key]"></div></div>
          </div>
        }
      </div>
    </div>
  `,
})
export class QualityCards {
  readonly before = input.required<QualityScore>();
  readonly after = input.required<QualityScore>();

  protected readonly dims: { key: DimKey; label: string }[] = [
    { key: 'completeness', label: 'Completeness' },
    { key: 'uniqueness', label: 'Uniqueness' },
    { key: 'validity', label: 'Validity' },
    { key: 'consistency', label: 'Consistency' },
    { key: 'usability', label: 'Usability' },
  ];

  protected readonly delta = computed(() => Math.round((this.after().score - this.before().score) * 10) / 10);
}