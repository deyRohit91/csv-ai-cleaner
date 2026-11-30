import { Component, inject, signal } from '@angular/core';

import { PARAM_HINTS, STEP_TYPES, Step, StepType } from '../../../core/models/plan.model';
import { WorkspaceStore } from '../workspace.store';

@Component({
  selector: 'app-plan-editor',
  template: `
    <div>
      <div class="card-head">
        <h2>Cleaning plan</h2>
        @if (store.dirty()) {
          <span class="badge warn">Unsaved changes</span>
        }
      </div>
      <p class="muted small plan-help">
        These steps determine what changes in the cleaned preview. Save your edits to update the preview; your file is not changed until you apply them.
      </p>

      <ol class="steps">
        @for (s of store.draft(); track s.id; let first = $first; let last = $last) {
          <li class="step" [class.off]="!s.enabled">
            <div class="step-top">
              <input type="checkbox" [checked]="s.enabled" (change)="store.toggle(s.id)" title="Turn step on or off" />
              <strong>{{ label(s.type) }}</strong>
              <span class="spacer"></span>
              <button class="icon" [disabled]="first" (click)="store.move(s.id, -1)" title="Move up">↑</button>
              <button class="icon" [disabled]="last" (click)="store.move(s.id, 1)" title="Move down">↓</button>
              <button class="icon" (click)="store.remove(s.id)" title="Remove step">✕</button>
            </div>
            @if (paramText(s); as text) {
              <code class="params">{{ text }}</code>
            }
            @if (s.reason) {
              <p class="muted small">{{ s.reason }}</p>
            }
          </li>
        } @empty {
          <li class="muted">The plan is empty. Add a step below.</li>
        }
      </ol>

      <details class="add">
        <summary>Advanced: add a custom step</summary>
        <div class="add-body">
          <select #typeSel (change)="pickType(typeSel.value)">
            @for (t of types; track t) {
              <option [value]="t" [selected]="t === newType()">{{ label(t) }}</option>
            }
          </select>
          <label class="muted small" for="step-params">Step settings (JSON)</label>
          <textarea id="step-params" #area rows="3" [value]="newParams()" (input)="newParams.set(area.value)"></textarea>
          @if (newType() === 'cast_type') {
            <p class="muted small">
              For dates, set <code>date_format</code> (for example <code>%d/%m/%Y</code>) or
              <code>dayfirst</code>. For numbers, set <code>decimal_separator</code> and
              <code>thousands_separator</code> to match the file.
            </p>
          }
          @if (newType() === 'fill_nulls') {
            <p class="muted small">
              <code>current_date</code> fills only when explicitly selected; the run records the date it used.
            </p>
          }
          @if (paramError()) {
            <p class="error-text small">{{ paramError() }}</p>
          }
          <button class="btn" (click)="addStep()">Add to plan</button>
        </div>
      </details>

      <div class="btn-row">
        <button class="btn btn-primary" [disabled]="!store.dirty() || store.isBusy()" (click)="store.saveAndPreview()">
          {{ store.busy() === 'saving' ? 'Saving…' : 'Save changes & update preview' }}
        </button>
        <button class="btn" [disabled]="!store.dirty() || store.isBusy()" (click)="store.discard()">Undo edits</button>
        <button class="btn" [disabled]="store.isBusy()" (click)="store.regenerate()">Reset to suggested plan</button>
      </div>
      <p class="muted small">
        Reset creates a fresh suggested plan. You can restore an earlier plan from Past plans.
      </p>
    </div>
  `,
})
export class PlanEditor {
  protected readonly store = inject(WorkspaceStore);

  protected readonly types = STEP_TYPES;
  protected readonly newType = signal<StepType>('fill_nulls');
  protected readonly newParams = signal<string>(PARAM_HINTS['fill_nulls']);
  protected readonly paramError = signal('');

  protected label(type: string): string {
    return type.replaceAll('_', ' ');
  }

  protected paramText(step: Step): string {
    return Object.keys(step.params).length > 0 ? JSON.stringify(step.params) : '';
  }

  protected pickType(value: string): void {
    const type = value as StepType;
    this.newType.set(type);
    this.newParams.set(PARAM_HINTS[type]);
    this.paramError.set('');
  }

  protected addStep(): void {
    let params: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(this.newParams());
      if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('not an object');
      }
      params = parsed as Record<string, unknown>;
    } catch {
      this.paramError.set('Params must be a JSON object, for example {"column": "city"}');
      return;
    }
    this.paramError.set('');
    this.store.add(this.newType(), params);
  }
}