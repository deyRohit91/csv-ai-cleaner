import { DecimalPipe } from '@angular/common';
import { Component, ElementRef, computed, effect, inject, signal, untracked, viewChild } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { RowsApi } from '../../../core/api/rows-api.service';
import type { RowFilter, RowOut, RowSource, RowsSummary } from '../../../core/models/rows.model';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceStore } from '../workspace.store';

const ROW_H = 34;
const VIEW_H = 560;
const OVERSCAN = 8;
const PAGE = 200;
const IDX_W = 70;
const NOTE_W = 260;
const COL_W = 180;

@Component({
  selector: 'app-row-grid',
  imports: [DecimalPipe],
  template: `
    <div class="rg-toolbar">
      <div class="seg">
        <button [class.on]="source() === 'after'" (click)="source.set('after')">
          Cleaned preview
        </button>
        <button [class.on]="source() === 'raw'" (click)="source.set('raw')">Original file</button>
      </div>
      <input #q class="rg-search" type="search" placeholder="Search every column…" (input)="onSearch(q.value)" />
    </div>

    @if (summary(); as s) {
      <div class="rg-filters">
        <button class="chip" [class.on]="filter() === 'all'" (click)="setFilter('all')">
          All rows · {{ s.total_rows | number }}
        </button>
        <button class="chip" [class.on]="filter() === 'issues'" (click)="setFilter('issues')">
          With issues · {{ s.rows_with_issues | number }}
        </button>
        <button class="chip" [class.on]="filter() === 'missing' && !column()" (click)="setFilter('missing')">
          Missing values · {{ s.rows_with_missing | number }} rows ({{ s.missing_cells | number }} cells)
        </button>
        <button class="chip" [class.on]="filter() === 'duplicates'" (click)="setFilter('duplicates')">
          Duplicates · {{ s.duplicate_rows | number }}
        </button>
        <button class="chip" [class.on]="filter() === 'spaces'" (click)="setFilter('spaces')">
          Extra spaces · {{ s.rows_with_spaces | number }}
        </button>
      </div>
      @if (missingCols().length > 0) {
        <div class="rg-filters">
          <span class="muted small">Missing by column:</span>
          @for (c of missingCols(); track c.column) {
            <button class="chip" [class.on]="column() === c.column" (click)="pickColumn(c.column)">
              {{ c.column }} · {{ c.missing | number }} ({{ c.missing_pct }}%)
            </button>
          }
        </div>
      }
    }

    @if (source() === 'after' && ready()) {
      @if (filter() === 'missing' && column(); as col) {
        <div class="fixbar">
          <strong>Fix "{{ col }}":</strong>
          <button class="btn btn-danger" [disabled]="store.isBusy() || total() === 0" (click)="deleteMatching(col)">
            Delete these {{ total() | number }} rows
          </button>
          <span class="muted small">or fill empty cells with</span>
          <input
            #fill
            class="rg-search fill"
            placeholder="a value, or median / mean / mode"
            (keydown.enter)="fillMissing(col, fill.value)"
          />
          <button class="btn" [disabled]="store.isBusy() || total() === 0" (click)="fillMissing(col, fill.value)">
            Fill
          </button>
        </div>
      } @else if (filter() === 'duplicates' && total() > 0) {
        <div class="fixbar">
          <strong>{{ total() | number }} duplicate row(s) are still in the cleaned data.</strong>
          <button class="btn btn-danger" [disabled]="store.isBusy()" (click)="removeDuplicates()">
            Remove duplicate rows
          </button>
        </div>
      } @else if (filter() === 'spaces' && total() > 0) {
        <div class="fixbar">
          <strong>Extra spaces found in {{ total() | number }} row(s).</strong>
          <button class="btn" [disabled]="store.isBusy()" (click)="trimSpaces()">Trim spaces in every column</button>
        </div>
      } @else if (filter() === 'missing' && !column() && total() > 0) {
        <div class="fixbar muted small">Pick a “Missing by column” chip above to delete or fill those rows.</div>
      }
    }

    <p class="muted small rg-info">
      @if (!ready()) {
        Loading rows…
      } @else {
        {{ total() | number }} row(s){{ isFiltered() ? ' match this filter' : '' }}. Scroll to see every row.
        Row 1 is the first data row, the header is not counted.
      }
    </p>
    @if (truncated()) {
      <div class="note rejected" style="margin-bottom: 8px">
        This file has {{ sourceTotal() | number }} rows. The viewer shows the first rows up to the view limit.
        Raise VIEW_MAX_ROWS in backend/.env to see more.
      </div>
    }

    <div class="rg-vp" #vp [style.height.px]="viewH" (scroll)="onScroll($event)">
      <div class="rg-hdr" [style.grid-template-columns]="template()" [style.width.px]="width()">
        <div class="rg-c rg-idx">#</div>
        <div class="rg-c">Row notes</div>
        @for (c of columns(); track c) {
          <div class="rg-c" [title]="c">
            {{ c }}
            @if (source() === 'after') {
              <button class="hdr-x" title="Drop this column" [disabled]="store.isBusy()" (click)="dropColumn(c)">✕</button>
            }
          </div>
        }
      </div>

      @if (ready() && total() === 0) {
        <div class="rg-empty muted">No rows match this filter.</div>
      }

      <div class="rg-body" [style.height.px]="total() * rowH" [style.width.px]="width()">
        @for (item of visible(); track item.index) {
          <div
            class="rg-row"
            [class.dup]="item.row !== null && isDup(item.row)"
            [class.hit]="item.row !== null && item.row.n === highlight()"
            [style.top.px]="item.index * rowH"
            [style.grid-template-columns]="template()"
            [style.width.px]="width()"
          >
            @if (item.row; as row) {
              <div class="rg-c rg-idx">{{ row.n }}</div>
              <div class="rg-c rg-notes" [title]="notesTitle(row)">
                @if (row.notes.length > 0) {
                  <span class="tag">{{ row.notes[0] }}</span>
                  @if (row.notes.length > 1) {
                    <span class="tag more">+{{ row.notes.length - 1 }}</span>
                  }
                }
              </div>
              @for (c of columns(); track c) {
                @let v = row.cells[c];
                <div class="rg-c" [class.miss]="row.missing.includes(c)" [title]="text(v)">
                  @if (v === null || v === undefined) {
                    <span class="null">null</span>
                  } @else if (v === '') {
                    <span class="empty">(blank)</span>
                  } @else {
                    {{ v }}
                  }
                </div>
              }
            } @else {
              <div class="rg-c rg-idx">…</div>
              <div class="rg-c muted">loading…</div>
            }
          </div>
        }
      </div>
    </div>
  `,
})
export class RowGrid {
  protected readonly store = inject(WorkspaceStore);
  private readonly api = inject(RowsApi);
  private readonly notify = inject(NotificationService);

  protected readonly rowH = ROW_H;
  protected readonly viewH = VIEW_H;

  protected readonly source = signal<RowSource>('after');
  protected readonly filter = signal<RowFilter>('all');
  protected readonly column = signal<string | null>(null);
  protected readonly search = signal('');

  protected readonly columns = signal<string[]>([]);
  protected readonly summary = signal<RowsSummary | null>(null);
  protected readonly total = signal(0);
  protected readonly truncated = signal(false);
  protected readonly sourceTotal = signal(0);
  protected readonly ready = signal(false);
  protected readonly pages = signal<Record<number, RowOut[]>>({});
  protected readonly scrollTop = signal(0);

  private generation = 0;
  private readonly inflight = new Set<string>();
  private timer: ReturnType<typeof setTimeout> | null = null;
  private readonly viewport = viewChild<ElementRef<HTMLElement>>('vp');
  private readonly searchBox = viewChild<ElementRef<HTMLInputElement>>('q');
  /** The row number to mark after a jump from the Text tab. */
  protected readonly highlight = signal<number | null>(null);

  protected readonly isFiltered = computed(() => this.filter() !== 'all' || this.search() !== '');
  protected readonly missingCols = computed(() => (this.summary()?.columns ?? []).filter((c) => c.missing > 0));
  protected readonly template = computed(
    () => `${IDX_W}px ${NOTE_W}px repeat(${this.columns().length}, ${COL_W}px)`,
  );
  protected readonly width = computed(() => IDX_W + NOTE_W + this.columns().length * COL_W);
  protected readonly first = computed(() => Math.max(0, Math.floor(this.scrollTop() / ROW_H) - OVERSCAN));
  protected readonly last = computed(() =>
    Math.min(this.total() - 1, Math.ceil((this.scrollTop() + VIEW_H) / ROW_H) + OVERSCAN),
  );
  protected readonly visible = computed(() => {
    const pages = this.pages();
    const list: { index: number; row: RowOut | null }[] = [];
    for (let i = this.first(); i <= this.last(); i++) {
      list.push({ index: i, row: pages[Math.floor(i / PAGE)]?.[i % PAGE] ?? null });
    }
    return list;
  });

  private readonly queryKey = computed(() =>
    JSON.stringify([
      this.store.id(), this.store.planVersion(), this.source(), this.filter(), this.column(), this.search(),
    ]),
  );

  constructor() {
    // Any change to the view or the plan starts again from the top.
    effect(() => {
      this.queryKey();
      untracked(() => this.reset());
    });
    // A request from the Text tab to show one row: scroll to it once the rows are loaded.
    effect(() => {
      const row = this.store.pendingJump();
      if (row !== null && this.ready()) {
        untracked(() => this.goToRow(row));
      }
    });
    // Scrolling loads the pages that the visible rows need.
    effect(() => {
      const from = Math.floor(this.first() / PAGE);
      const to = Math.floor(this.last() / PAGE);
      untracked(() => {
        for (let page = from; page <= to; page++) {
          void this.fetchPage(page);
        }
      });
    });
  }

  // ---------- jump to a row ----------
  private goToRow(row: number): void {
    const needsReset =
      this.source() !== 'after' || this.filter() !== 'all' || this.column() !== null || this.search() !== '';
    if (needsReset) {
      const box = this.searchBox()?.nativeElement;
      if (box) {
        box.value = '';
      }
      this.source.set('after');
      this.filter.set('all');
      this.column.set(null);
      this.search.set('');
      return; // the grid reloads, and this runs again when the rows are ready
    }
    this.store.pendingJump.set(null);
    if (row > this.total()) {
      this.notify.info('That row is not in the data any more.');
      return;
    }
    const top = Math.max(0, (row - 3) * ROW_H);
    const viewport = this.viewport()?.nativeElement;
    if (viewport) {
      viewport.scrollTop = top;
    }
    this.scrollTop.set(top);
    this.highlight.set(row);
    setTimeout(() => this.highlight.set(null), 4000);
  }


  // ---------- template helpers ----------
  protected isDup(row: RowOut): boolean {
    return row.notes.some((n) => n.startsWith('Duplicate'));
  }

  protected notesTitle(row: RowOut): string {
    return row.notes.join('\n');
  }

  protected text(value: unknown): string {
    return value === null || value === undefined ? 'null' : String(value);
  }

  // ---------- filters ----------
  protected setFilter(filter: RowFilter): void {
    this.column.set(null);
    this.filter.set(filter);
  }

  protected pickColumn(column: string): void {
    if (this.column() === column) {
      this.setFilter('all');
      return;
    }
    this.filter.set('missing');
    this.column.set(column);
  }

  protected onSearch(value: string): void {
    if (this.timer) {
      clearTimeout(this.timer);
    }
    this.timer = setTimeout(() => this.search.set(value.trim()), 300);
  }

  protected onScroll(event: Event): void {
    this.scrollTop.set((event.target as HTMLElement).scrollTop);
  }

  // ---------- fixes (each one becomes a plan step and a new version) ----------
  protected async deleteMatching(column: string): Promise<void> {
    const n = this.total();
    const ok = confirm(
      `Delete ${n} row(s) where "${column}" is empty?\n\nThis updates your cleaning plan. You can restore an earlier plan from Past plans.`,
    );
    if (ok) {
      await this.store.addStepNow(
        'drop_rows_where',
        { column, op: 'is_missing' },
        `Delete rows where ${column} is missing`,
      );
    }
  }

  protected async fillMissing(column: string, raw: string): Promise<void> {
    const value = raw.trim();
    if (!value) {
      this.notify.info('Type a value to fill with, or median / mean / mode.');
      return;
    }
    const kind = value.toLowerCase();
    const params = ['median', 'mean', 'mode'].includes(kind)
      ? { column, strategy: kind }
      : { column, strategy: 'constant', value };
    await this.store.addStepNow('fill_nulls', params, `Fill missing ${column} with ${value}`);
  }

  protected async dropColumn(column: string): Promise<void> {
    const ok = confirm(
      `Drop the column "${column}" from the cleaned file?\n\nThis updates your cleaning plan. You can restore an earlier plan from Past plans.`,
    );
    if (!ok) {
      return;
    }
    if (this.column() === column) {
      this.setFilter('all');
    }
    await this.store.addStepNow('drop_column', { column }, `Drop column ${column}`);
  }

  protected async removeDuplicates(): Promise<void> {
    await this.store.addStepNow('drop_duplicate_rows', {}, 'Remove duplicate rows');
  }

  protected async trimSpaces(): Promise<void> {
    await this.store.addStepNow('trim_whitespace', {}, 'Trim spaces in every column');
  }

  // ---------- loading ----------
  private reset(): void {
    this.generation++;
    this.inflight.clear();
    this.pages.set({});
    this.total.set(0);
    this.ready.set(false);
    this.scrollTop.set(0);
    const viewport = this.viewport()?.nativeElement;
    if (viewport) {
      viewport.scrollTop = 0;
    }
    void this.fetchPage(0);
  }

  private async fetchPage(page: number): Promise<void> {
    const generation = this.generation;
    const key = `${generation}:${page}`;
    if (page < 0 || this.inflight.has(key) || this.pages()[page]) {
      return;
    }
    this.inflight.add(key);
    try {
      const response = await firstValueFrom(
        this.api.rows(this.store.id(), {
          source: this.source(),
          filter: this.filter(),
          column: this.column(),
          search: this.search(),
          offset: page * PAGE,
          limit: PAGE,
        }),
      );
      if (generation !== this.generation) {
        return;
      }
      this.columns.set(response.columns);
      this.summary.set(response.summary);
      this.total.set(response.total);
      this.truncated.set(response.truncated);
      this.sourceTotal.set(response.source_total_rows);
      this.ready.set(true);
      this.pages.update((p) => ({ ...p, [page]: response.rows }));
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.inflight.delete(key);
    }
  }
}