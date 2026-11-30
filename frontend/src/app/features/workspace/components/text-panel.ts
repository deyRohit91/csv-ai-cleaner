import { DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { TextApi } from '../../../core/api/text-api.service';
import type { AppendStep } from '../../../core/models/columns.model';
import type { TextColumnInfo, TextSummary } from '../../../core/models/text.model';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceStore } from '../workspace.store';

const WORDS_SHOWN = 15;

@Component({
  selector: 'app-text-panel',
  imports: [DecimalPipe],
  template: `
    @if (loading() && !summary()) {
      <p class="muted">Analysing text…</p>
    } @else if (failed()) {
      <div class="card center">
        <p>Could not analyse the text.</p>
        <button class="btn" (click)="reload()">Try again</button>
      </div>
    } @else if (columns().length === 0) {
      <div class="card center">
        <p>No text columns found in the cleaned data.</p>
        <p class="muted small">Text analysis needs columns with words, such as reviews, comments or feedback.</p>
      </div>
    } @else if (summary(); as s) {
      <div class="tp-bar">
        <span class="muted small">Text column</span>
        <select #sel (change)="choose(sel.value)">
          @for (c of columns(); track c.column) {
            <option [value]="c.column" [selected]="c.column === column()">
              {{ c.column }} · avg {{ c.avg_words }} words{{ c.is_free_text ? '' : ' (short values)' }}
            </option>
          }
        </select>
        <span class="muted small">
          {{ loading() ? 'Updating…' : 'Follows your saved plan. Sentiment is English only (VADER).' }}
        </span>
      </div>

      @if (s.truncated) {
        <div class="note rejected" style="margin-bottom: 8px">
          Only the first rows of this large file were analysed. Raise VIEW_MAX_ROWS in backend/.env to include more.
        </div>
      }

      <div class="tp-stats">
        <div class="stat"><strong>{{ s.rows_analyzed | number }}</strong><span>rows with text</span></div>
        <div class="stat"><strong>{{ s.rows_empty | number }}</strong><span>empty</span></div>
        <div class="stat"><strong>{{ s.avg_words ?? '—' }}</strong><span>average words</span></div>
        <div class="stat"><strong>{{ s.median_words ?? '—' }}</strong><span>median words</span></div>
        <div class="stat"><strong>{{ s.max_words | number }}</strong><span>longest</span></div>
      </div>

      <h3 class="tp-h">Sentiment</h3>
      <div class="stack" title="Share of rows by sentiment">
        <div class="seg-pos" [style.width.%]="share(s.sentiment.positive)"></div>
        <div class="seg-neu" [style.width.%]="share(s.sentiment.neutral)"></div>
        <div class="seg-neg" [style.width.%]="share(s.sentiment.negative)"></div>
      </div>
      <div class="legend">
        <span><i class="dot seg-pos"></i>Positive {{ s.sentiment.positive | number }} ({{ share(s.sentiment.positive) | number: '1.0-0' }}%)</span>
        <span><i class="dot seg-neu"></i>Neutral {{ s.sentiment.neutral | number }} ({{ share(s.sentiment.neutral) | number: '1.0-0' }}%)</span>
        <span><i class="dot seg-neg"></i>Negative {{ s.sentiment.negative | number }} ({{ share(s.sentiment.negative) | number: '1.0-0' }}%)</span>
        <span class="muted">Average score {{ s.sentiment.avg_score ?? '—' }} (−1 to +1)</span>
      </div>

      <div class="tp-grid">
        <section>
          <h3 class="tp-h">Most used words <span class="muted small">(rows that contain the word)</span></h3>
          @for (w of words(); track w.word) {
            <div class="wrow">
              <span class="wlabel" [title]="w.word">{{ w.word }}</span>
              <div
                class="wbar"
                [title]="w.count + ' rows: ' + w.positive + ' positive, ' + w.neutral + ' neutral, ' + w.negative + ' negative'"
              >
                <div class="seg-pos" [style.width.%]="bar(w.positive, maxWord())"></div>
                <div class="seg-neu" [style.width.%]="bar(w.neutral, maxWord())"></div>
                <div class="seg-neg" [style.width.%]="bar(w.negative, maxWord())"></div>
              </div>
              <span class="wcount">{{ w.count | number }}</span>
            </div>
          } @empty {
            <p class="muted small">No words to show.</p>
          }
          @if (s.top_words.length > wordsShown) {
            <button class="icon" (click)="showAll.set(!showAll())">
              {{ showAll() ? 'Show fewer' : 'Show all ' + s.top_words.length }}
            </button>
          }
          <p class="muted small">Bar colours show the sentiment of the rows the word appears in.</p>
        </section>

        <section>
          <h3 class="tp-h">Length of the text <span class="muted small">(words per row)</span></h3>
          @for (b of s.length_buckets; track b.label) {
            <div class="wrow">
              <span class="wlabel">{{ b.label }}</span>
              <div class="wbar"><div class="seg-len" [style.width.%]="bar(b.count, maxBucket())"></div></div>
              <span class="wcount">{{ b.count | number }}</span>
            </div>
          }

          <h3 class="tp-h">Common phrases <span class="muted small">(two words, in 2+ rows)</span></h3>
          @for (p of s.top_phrases; track p.phrase) {
            <div class="phrase"><span>{{ p.phrase }}</span><span class="badge">{{ p.count | number }}</span></div>
          } @empty {
            <p class="muted small">No phrase appears in more than one row.</p>
          }
        </section>
      </div>

      <div class="tp-grid">
        <section>
          <h3 class="tp-h">Most positive examples</h3>
          @for (e of s.top_positive; track e.row) {
            <div class="example pos">
              <div>{{ e.text }}</div>
              <div class="muted small">
                score {{ e.score }} ·
                <button class="link" (click)="store.requestJump(e.row)">Go to row {{ e.row | number }}</button>
              </div>
            </div>
          } @empty {
            <p class="muted small">No positive rows.</p>
          }
        </section>
        <section>
          <h3 class="tp-h">Most negative examples</h3>
          @for (e of s.top_negative; track e.row) {
            <div class="example neg">
              <div>{{ e.text }}</div>
              <div class="muted small">
                score {{ e.score }} ·
                <button class="link" (click)="store.requestJump(e.row)">Go to row {{ e.row | number }}</button>
              </div>
            </div>
          } @empty {
            <p class="muted small">No negative rows.</p>
          }
        </section>
      </div>

      <div class="tp-add">
        <strong>Turn this analysis into columns for “{{ column() }}”</strong>
        <div class="tp-opts">
          <label>
            <input #o1 type="checkbox" [checked]="wantStats()" [disabled]="hasColumn('word_count')" (change)="wantStats.set(o1.checked)" />
            Word and character counts{{ hasColumn('word_count') ? ' (already added)' : '' }}
          </label>
          <label>
            <input #o2 type="checkbox" [checked]="wantSentiment()" [disabled]="hasColumn('sentiment_label')" (change)="wantSentiment.set(o2.checked)" />
            Sentiment score and label{{ hasColumn('sentiment_label') ? ' (already added)' : '' }}
          </label>
          <label>
            <input #o3 type="checkbox" [checked]="wantKeywords()" [disabled]="hasColumn('keywords')" (change)="wantKeywords.set(o3.checked)" />
            Top 3 keywords per row{{ hasColumn('keywords') ? ' (already added)' : '' }}
          </label>
        </div>
        <button class="btn btn-primary" [disabled]="store.isBusy()" (click)="addColumns()">
          {{ store.busy() === 'adding' ? 'Adding…' : 'Add columns to the plan' }}
        </button>
        <span class="muted small">Added columns are saved in your cleaning plan. You can restore an earlier plan from Past plans.</span>
      </div>
    }
  `,
})
export class TextPanel {
  protected readonly store = inject(WorkspaceStore);
  private readonly api = inject(TextApi);
  private readonly notify = inject(NotificationService);

  protected readonly wordsShown = WORDS_SHOWN;
  protected readonly columns = signal<TextColumnInfo[]>([]);
  protected readonly column = signal<string | null>(null);
  protected readonly summary = signal<TextSummary | null>(null);
  protected readonly loading = signal(true);
  protected readonly failed = signal(false);
  protected readonly showAll = signal(false);
  protected readonly wantStats = signal(true);
  protected readonly wantSentiment = signal(true);
  protected readonly wantKeywords = signal(true);

  private generation = 0;

  /** Columns of the current preview, so options for columns that already exist can be switched off. */
  private readonly existing = computed(() => new Set(this.store.result()?.after.columns ?? []));
  protected readonly maxWord = computed(() => this.summary()?.top_words[0]?.count ?? 0);
  protected readonly maxBucket = computed(() =>
    Math.max(0, ...(this.summary()?.length_buckets.map((b) => b.count) ?? [])),
  );
  protected readonly words = computed(() => {
    const all = this.summary()?.top_words ?? [];
    return this.showAll() ? all : all.slice(0, WORDS_SHOWN);
  });

  constructor() {
    // Starts again whenever the saved plan changes, because the columns may have changed too.
    effect(() => {
      this.store.planVersion();
      untracked(() => void this.reload());
    });
  }

  // ---------- numbers for the charts ----------
  protected share(count: number): number {
    const total = this.summary()?.rows_analyzed ?? 0;
    return total > 0 ? (100 * count) / total : 0;
  }

  protected bar(value: number, max: number): number {
    return max > 0 ? (100 * value) / max : 0;
  }

  protected hasColumn(suffix: string): boolean {
    return this.existing().has(`${this.column()}_${suffix}`);
  }

  // ---------- loading ----------
  protected async reload(): Promise<void> {
    const generation = ++this.generation;
    this.loading.set(true);
    this.failed.set(false);
    try {
      const columns = await firstValueFrom(this.api.columns(this.store.id()));
      if (generation !== this.generation) {
        return;
      }
      this.columns.set(columns);
      const keep = columns.find((c) => c.column === this.column());
      const chosen = keep ?? columns.find((c) => c.is_free_text) ?? columns[0] ?? null;
      this.column.set(chosen?.column ?? null);
      const summary = chosen ? await firstValueFrom(this.api.summary(this.store.id(), chosen.column)) : null;
      if (generation !== this.generation) {
        return;
      }
      this.summary.set(summary);
    } catch {
      if (generation === this.generation) {
        this.failed.set(true);
      }
    } finally {
      if (generation === this.generation) {
        this.loading.set(false);
      }
    }
  }

  protected async choose(name: string): Promise<void> {
    const generation = ++this.generation;
    this.column.set(name);
    this.loading.set(true);
    this.failed.set(false);
    try {
      const summary = await firstValueFrom(this.api.summary(this.store.id(), name));
      if (generation === this.generation) {
        this.summary.set(summary);
      }
    } catch {
      if (generation === this.generation) {
        this.failed.set(true);
      }
    } finally {
      if (generation === this.generation) {
        this.loading.set(false);
      }
    }
  }

  // ---------- add columns ----------
  protected async addColumns(): Promise<void> {
    const column = this.column();
    if (!column) {
      return;
    }
    const steps: AppendStep[] = [];
    if (this.wantStats() && !this.hasColumn('word_count')) {
      steps.push({
        type: 'text_stats',
        params: { column, metrics: ['word_count', 'char_count'] },
        reason: 'Word and character counts',
      });
    }
    if (this.wantSentiment() && !this.hasColumn('sentiment_label')) {
      steps.push({ type: 'sentiment', params: { column }, reason: 'English sentiment' });
    }
    if (this.wantKeywords() && !this.hasColumn('keywords')) {
      steps.push({ type: 'keywords', params: { column, top_n: 3 }, reason: 'Top keywords per row' });
    }
    if (steps.length === 0) {
      this.notify.info('Nothing new to add. Tick an option that is not added yet.');
      return;
    }
    await this.store.addColumns(steps, `Add text columns for ${column}`, []);
  }
}