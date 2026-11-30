import { Component, computed, effect, inject, signal, untracked } from '@angular/core';

import type { AppendStep } from '../../../core/models/columns.model';
import { WorkspaceStore } from '../workspace.store';

function collectStrings(value: unknown, out: string[] = []): string[] {
  if (typeof value === 'string') {
    out.push(value);
  } else if (Array.isArray(value)) {
    value.forEach((v) => collectStrings(v, out));
  } else if (value !== null && typeof value === 'object') {
    Object.values(value as Record<string, unknown>).forEach((v) => collectStrings(v, out));
  }
  return out;
}

@Component({
  selector: 'app-column-ideas',
  template: `
    <div class="ideas">
      <p class="muted small">
        The AI looks at your cleaned data and suggests new columns. Nothing changes until you add them.
      </p>
      <button
        class="btn btn-primary"
        [disabled]="store.isBusy() || !store.aiEnabled()"
        [title]="store.aiEnabled() ? '' : 'Add GROQ_API_KEY to backend/.env'"
        (click)="store.askForColumns()"
      >
        {{ store.busy() === 'suggest' ? 'AI is looking at your data…' : store.suggestions() ? '✨ Ask again' : '✨ Suggest new columns' }}
      </button>

      @if (store.suggestions(); as s) {
        @if (store.suggestionsStale()) {
          <div class="note rejected">The plan changed since these ideas were made. Ask again for fresh ones.</div>
        }
        <p class="small ideas-summary">{{ s.summary }}</p>

        @for (g of s.suggestions; track g.key) {
          <div class="idea" [class.on]="isOn(g.key)">
            <input type="checkbox" [checked]="isOn(g.key)" (change)="toggle(g.key)" />
            <div class="idea-body">
              <strong class="clickable" (click)="toggle(g.key)">{{ label(g.type) }}</strong>
              <div class="chips-row">
                @for (c of g.new_columns; track c) {
                  <span class="newcol">{{ c }}</span>
                }
              </div>
              <div class="small">{{ g.reason }}</div>
              @if (needs(g.key); as need) {
                <div class="small muted">Goes together with: {{ need }}</div>
              }
              <details>
                <summary class="small muted">Show settings</summary>
                <code>{{ settingsOf(g.params) }}</code>
              </details>
            </div>
          </div>
        } @empty {
          <p class="muted small">No new columns to add right now.</p>
        }

        @if (s.suggestions.length > 0) {
          <div class="btn-row">
            <button class="btn btn-primary" [disabled]="store.isBusy() || selected().length === 0" (click)="addSelected()">
              {{ store.busy() === 'adding' ? 'Adding…' : 'Add ' + selected().length + ' to the plan' }}
            </button>
            <button class="btn" (click)="selectAll()">Select all</button>
            <button class="btn" (click)="selected.set([])">None</button>
          </div>
        }

        @if (s.warnings.length > 0) {
          <details class="ideas-skipped">
            <summary class="small muted">{{ s.warnings.length }} idea(s) were skipped</summary>
            @for (w of s.warnings; track $index) {
              <div class="small muted">✕ {{ w }}</div>
            }
          </details>
        }
      }
    </div>
  `,
})
export class ColumnIdeas {
  protected readonly store = inject(WorkspaceStore);
  protected readonly selected = signal<string[]>([]);

  /** For each idea, the other ideas whose new columns it uses (for example a split and the idea that reads its result). */
  private readonly deps = computed(() => {
    const ideas = this.store.suggestions()?.suggestions ?? [];
    const owner = new Map<string, string>();
    for (const idea of ideas) {
      for (const column of idea.new_columns) {
        owner.set(column, idea.key);
      }
    }
    const map = new Map<string, string[]>();
    for (const idea of ideas) {
      const found = new Set<string>();
      for (const text of collectStrings(idea.params)) {
        const producer = owner.get(text);
        if (producer && producer !== idea.key) {
          found.add(producer);
        }
      }
      map.set(idea.key, [...found]);
    }
    return map;
  });

  constructor() {
    // New ideas arrive with everything ticked.
    effect(() => {
      const current = this.store.suggestions();
      untracked(() => this.selected.set(current ? current.suggestions.map((s) => s.key) : []));
    });
  }

  protected isOn(key: string): boolean {
    return this.selected().includes(key);
  }

  protected label(type: string): string {
    const text = type.replaceAll('_', ' ');
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  protected settingsOf(params: Record<string, unknown>): string {
    return JSON.stringify(params);
  }

  protected needs(key: string): string {
    const ideas = this.store.suggestions()?.suggestions ?? [];
    return (this.deps().get(key) ?? [])
      .map((k) => ideas.find((i) => i.key === k)?.new_columns.join(', ') ?? k)
      .join(' · ');
  }

  protected toggle(key: string): void {
    const on = new Set(this.selected());
    if (on.has(key)) {
      this.removeWithDependents(on, key);
    } else {
      this.addWithDependencies(on, key);
    }
    this.selected.set([...on]);
  }

  protected selectAll(): void {
    this.selected.set((this.store.suggestions()?.suggestions ?? []).map((s) => s.key));
  }

  protected async addSelected(): Promise<void> {
    const ideas = this.store.suggestions()?.suggestions ?? [];
    const chosen = ideas.filter((i) => this.selected().includes(i.key));
    const steps: AppendStep[] = chosen.map((i) => ({ type: i.type, params: i.params, reason: i.reason }));
    const count = chosen.reduce((total, i) => total + i.new_columns.length, 0);
    const note = `Added ${count} AI column${count === 1 ? '' : 's'}`;
    await this.store.addColumns(steps, note, chosen.map((i) => i.key));
  }

  // Ticking an idea also ticks the ideas it needs. Unticking one also unticks the ideas that need it.
  private addWithDependencies(on: Set<string>, key: string): void {
    if (on.has(key)) {
      return;
    }
    on.add(key);
    for (const dep of this.deps().get(key) ?? []) {
      this.addWithDependencies(on, dep);
    }
  }

  private removeWithDependents(on: Set<string>, key: string): void {
    on.delete(key);
    for (const [other, needed] of this.deps()) {
      if (on.has(other) && needed.includes(key)) {
        this.removeWithDependents(on, other);
      }
    }
  }
}