import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { DatasetApi } from '../../../core/api/dataset-api.service';
import type { AppendStep } from '../../../core/models/columns.model';
import type { DataInspectionResult } from '../../../core/models/dataset.model';
import { WorkspaceStore } from '../workspace.store';

const INSPECT_EXAMPLES = [
  'df.info()',
  'df.dtypes',
  'df.isna().sum()',
  'df.describe()',
  'df.head(10)',
];

const EDIT_EXAMPLES = [
  {
    label: 'Decode escape codes',
    expression: 'df["citation"] = decode_escaped_text(df["citation"])',
  },
  {
    label: 'Trim whitespace',
    expression: 'df["citation"] = df["citation"].str.replace(r"\\s+", " ", regex=True).str.strip()',
  },
  {
    label: 'Replace text',
    expression: 'df["column"] = df["column"].str.replace("old", "new", regex=False)',
  },
  {
    label: 'Fill missing',
    expression: 'df["column"] = df["column"].fillna("Unknown")',
  },
  {
    label: 'Drop missing rows',
    expression: 'df = df[df["column"].notna()]',
  },
  {
    label: 'Convert type',
    expression: 'df["column"] = df["column"].astype("int")',
  },
];

@Component({
  selector: 'app-data-inspector',
  template: `
    <section class="di-panel">
      <div class="card-head">
        <div>
          <h2>Manual data inspection and edits</h2>
          <p class="muted small di-help">
            Inspect the original upload or the current cleaning-plan output. CSV files do not store data types;
            the current-plan view shows types produced by cleaning steps such as date and number casts.
            Only supported read-only checks and edit statements are accepted; arbitrary Python is not executed.
          </p>
        </div>
      </div>

      <div class="seg di-mode" role="group" aria-label="Data tool mode">
        <button type="button" [class.on]="mode() === 'inspect'" (click)="setMode('inspect')">Inspect data</button>
        <button type="button" [class.on]="mode() === 'edit'" (click)="setMode('edit')">Edit data</button>
      </div>

      @if (mode() === 'inspect') {
        <label class="di-source">
          Inspect
          <select #source [value]="inspectSource()" (change)="inspectSource.set(source.value === 'raw' ? 'raw' : 'after')">
            <option value="after">After current cleaning plan</option>
            <option value="raw">Original uploaded data</option>
          </select>
        </label>
        <div class="chips" aria-label="Example checks">
          @for (example of inspectExamples; track example) {
            <button class="chip" type="button" (click)="setExpression(example)">{{ example }}</button>
          }
        </div>
        <p class="muted small di-example">
          For a column, try <code>df["column"].value_counts()</code> or
          <code>df[df["column"] == "value"].head(10)</code>.
        </p>
      } @else {
        <div class="chips" aria-label="Example edits">
          @for (example of editExamples; track example.label) {
            <button class="chip" type="button" (click)="setExpression(example.expression)">{{ example.label }}</button>
          }
        </div>
        <p class="muted small di-example">
          Use “Decode escape codes” for literal sequences like <code>\u2019</code> or <code>\uD83D\uDE0A</code>.
          Enter multiple supported assignments on separate lines to apply them in order. Edits update the planned preview;
          click “Apply changes to file” to save them, then download the CSV.
        </p>
      }

      <form class="di-form" (submit)="submit($event)">
        <label for="data-inspection-query">
          {{ mode() === 'inspect' ? 'Enter a read-only expression' : 'Enter supported edit statement(s)' }}
        </label>
        <textarea
          #query
          id="data-inspection-query"
          rows="5"
          maxlength="1500"
          spellcheck="false"
          [value]="expression()"
          (input)="onExpressionInput(query.value)"
          [placeholder]="mode() === 'inspect' ? 'df.info()' : 'df[&quot;column&quot;] = df[&quot;column&quot;].str.strip()'"
        ></textarea>
        <button class="btn btn-primary" type="submit" [disabled]="running() || !expression().trim() || store.isBusy()">
          @if (running()) {
            {{ mode() === 'inspect' ? 'Checking…' : 'Adding edit…' }}
          } @else {
            {{ mode() === 'inspect' ? 'Run check' : 'Add edits to plan' }}
          }
        </button>
      </form>

      @if (error()) {
        <p class="error-text" role="alert">{{ error() }}</p>
      }
      @if (result(); as output) {
        @if (output.truncated) {
          <p class="muted small">Showing a limited result. Narrow the expression to inspect more specific data.</p>
        }
        <pre class="di-output">{{ output.output }}</pre>
      }
    </section>
  `,
})
export class DataInspector {
  private readonly api = inject(DatasetApi);
  protected readonly store = inject(WorkspaceStore);

  protected readonly inspectExamples = INSPECT_EXAMPLES;
  protected readonly editExamples = EDIT_EXAMPLES;
  protected readonly mode = signal<'inspect' | 'edit'>('inspect');
  protected readonly inspectSource = signal<'raw' | 'after'>('after');
  protected readonly expression = signal('df.info()');
  protected readonly running = signal(false);
  protected readonly error = signal('');
  protected readonly result = signal<DataInspectionResult | null>(null);

  protected setExpression(expression: string): void {
    this.expression.set(expression);
    this.error.set('');
  }

  protected onExpressionInput(expression: string): void {
    this.expression.set(expression);
    this.error.set('');
    this.result.set(null);
    if (this.mode() === 'inspect' && /^\s*df(?:\s*\[[^\]]+\])?\s*=(?!=)/.test(expression)) {
      this.mode.set('edit');
    }
  }

  protected setMode(mode: 'inspect' | 'edit'): void {
    this.mode.set(mode);
    this.error.set('');
    this.result.set(null);
    this.expression.set(mode === 'inspect' ? 'df.info()' : EDIT_EXAMPLES[0].expression);
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    const expression = this.expression().trim();
    if (!expression || this.running()) {
      return;
    }

    this.running.set(true);
    this.error.set('');
    this.result.set(null);
    try {
      if (this.mode() === 'inspect') {
        this.result.set(
          await firstValueFrom(this.api.inspect(this.store.id(), expression, this.inspectSource())),
        );
      } else {
        const response = await firstValueFrom(this.api.manualEdit(this.store.id(), expression));
        const additions: AppendStep[] = response.steps.map((step) => ({
          type: step.type,
          params: step.params,
          reason: step.reason,
        }));
        await this.store.addStepsNow(additions, 'Manual edit');
      }
    } catch (error: unknown) {
      this.error.set(
        error instanceof HttpErrorResponse && typeof error.error?.error?.message === 'string'
          ? error.error.error.message
          : 'Could not run this operation. Try a supported expression.',
      );
    } finally {
      this.running.set(false);
    }
  }
}
