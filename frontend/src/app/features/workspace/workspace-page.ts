import { Component, OnInit, effect, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ChangeLog } from './components/change-log';
import { ChatPanel } from './components/chat-panel';
import { ColumnIdeas } from './components/column-ideas';
import { DataInspector } from './components/data-inspector';
import { FindingsPanel } from './components/findings-panel';
import { GoldAnalyticsPanel } from './components/gold-analytics-panel';
import { PlanEditor } from './components/plan-editor';
import { PlanVersions } from './components/plan-versions';
import { ProfilePanel } from './components/profile-panel';
import { QualityCards } from './components/quality-cards';
import { RowGrid } from './components/row-grid';
import { TextPanel } from './components/text-panel';
import { WorkspaceStore } from './workspace.store';

@Component({
  selector: 'app-workspace-page',
  imports: [
    RouterLink, QualityCards, RowGrid, PlanEditor, ChangeLog, ProfilePanel, ChatPanel, PlanVersions,
    FindingsPanel,
    GoldAnalyticsPanel, TextPanel, ColumnIdeas, DataInspector,
  ],
  providers: [WorkspaceStore],
  template: `
    @if (store.loading()) {
      <div class="center muted">Loading dataset…</div>
    } @else if (store.loadFailed() || !store.dataset()) {
      <div class="card center">
        <p>Could not load this dataset.</p>
        <a routerLink="/" class="btn">Back to upload</a>
      </div>
    } @else {
      @let ds = store.dataset()!;

      <section class="head">
        <div>
          <a routerLink="/" class="back">← All files</a>
          <h1>{{ ds.filename }}</h1>
          <p class="muted">
            {{ ds.row_count }} rows · {{ ds.col_count }} columns · {{ ds.encoding }}
            <span class="badge" [attr.data-status]="ds.status">{{ ds.status }}</span>
            @if (ds.bronze_table_version !== null) {
              <span class="badge">Bronze Delta v{{ ds.bronze_table_version }}</span>
            }
            @if (ds.silver_table_version !== null) {
              <span class="badge">Silver Delta v{{ ds.silver_table_version }}</span>
            }
          </p>
        </div>
        <div class="actions">
          @if (store.isCleaned()) {
            <div class="download-control">
              <label>
                <span>File name (.csv)</span>
                <input
                  #filename
                  type="text"
                  maxlength="180"
                  autocomplete="off"
                  aria-label="CSV download filename"
                  [value]="downloadName() || defaultDownloadName(ds.filename)"
                  (input)="downloadName.set(filename.value)"
                />
              </label>
              <a class="btn" [href]="store.downloadUrl(downloadFilename(ds.filename))" download>Download CSV</a>
            </div>
          }
          <button
            class="btn"
            [disabled]="store.isBusy() || !store.aiEnabled()"
            [title]="store.aiEnabled() ? 'Let the AI review the file and write a plan' : 'Add GROQ_API_KEY to backend/.env'"
            (click)="store.buildWithAi()"
          >
            {{ store.busy() === 'ai' ? 'Creating plan…' : 'Create plan with AI' }}
          </button>
          <button
            class="btn btn-primary"
            [disabled]="store.isBusy() || store.noCleaningNeeded()"
            [title]="store.noCleaningNeeded() ? 'The assessment found no cleaning issues' : 'Apply the reviewed plan'"
            (click)="store.apply()"
          >
            {{ store.busy() === 'applying' ? 'Applying changes…' : 'Apply changes to file' }}
          </button>
        </div>
      </section>
      @if (ds.assessment; as assessment) {
        <section class="workflow-hint" [attr.data-verdict]="assessment.verdict">
          <strong>
            @switch (assessment.verdict) {
              @case ('clean') { No cleaning needed }
              @case ('minor') { Minor cleaning recommended }
              @case ('needs_cleaning') { Cleaning recommended }
            }
          </strong>
          {{ assessment.summary }}
          @if (assessment.issues.length > 0) {
            <ul class="assessment-issues">
              @for (issue of assessment.issues; track issue.code + $index) {
                <li>
                  <strong>{{ issue.title }}:</strong> {{ issue.description }}
                  @if (issue.unconvertible_rows) {
                    <span class="muted small">
                      Examples to review: {{ issue.unconvertible_examples.join(', ') }}
                    </span>
                  }
                </li>
              }
            </ul>
          }
        </section>
      }
      @if (store.runStatus(); as run) {
        @if (run.status === 'queued' || run.status === 'running') {
          <p class="workflow-hint">
            <strong>Cleaning run {{ run.status }}.</strong> You can keep this page open while the result is prepared.
          </p>
        } @else if (run.status === 'failed') {
          <p class="workflow-hint">
            <strong>Cleaning run failed.</strong> {{ run.error_message }} You can update the plan and try again.
          </p>
        }
      }
      @if (!store.runStatus() || store.runStatus()?.status === 'succeeded') {
        <p class="workflow-hint">
          <strong>Review before cleaning:</strong> Check the detected issues and suggested steps. Your original stays unchanged until you apply the plan.
        </p>
      }
      <p class="muted small">
        @if (store.aiEnabled() && store.aiSamplesEnabled()) {
          Redacted dataset examples may be sent to AI (configured by the server).
        } @else {
          Dataset examples are not sent to AI.
        }
      </p>

      @if (store.result(); as r) {
        <app-quality-cards [before]="r.quality_before" [after]="r.quality_after" />
        @if (r.silver_table_version !== null) {
          <p class="muted small">Saved as Delta Silver table version {{ r.silver_table_version }}.</p>
        }
        @if (r.rejected_count > 0) {
          <p class="workflow-hint">
            {{ r.rejected_count }} row(s) fail the validation rules and are excluded from the cleaned data.
            @if (r.applied) {
              <a class="btn" [href]="store.rejectedDownloadUrl()" download>Download rejected rows</a>
            } @else {
              Apply the plan to save and download them separately.
            }
          </p>
        }

        <div class="layout" [class.wide]="wide()">
          <section class="card">
            <div class="tabs">
              <button [class.on]="tab() === 'data'" (click)="tab.set('data')">Data</button>
              <button [class.on]="tab() === 'findings'" (click)="tab.set('findings')">
                Findings{{ store.findings().length ? ' (' + store.findings().length + ')' : '' }}
              </button>
              <button [class.on]="tab() === 'text'" (click)="tab.set('text')">Text</button>
              <button [class.on]="tab() === 'log'" (click)="tab.set('log')">Changes made</button>
              <button [class.on]="tab() === 'columns'" (click)="tab.set('columns')">Columns</button>
              <button [class.on]="tab() === 'analytics'" (click)="tab.set('analytics')">Gold analytics</button>
              <span class="spacer"></span>
              <button (click)="wide.set(!wide())">{{ wide() ? 'Show assistant tools' : 'Hide assistant tools' }}</button>
            </div>

            @switch (tab()) {
              @case ('data') {
                <app-row-grid />
                <app-data-inspector />
              }
              @case ('findings') {
                <app-findings-panel />
              }
              @case ('text') {
                <app-text-panel />
              }
              @case ('log') {
                <app-change-log [entries]="r.change_log" />
              }
              @case ('columns') {
                <app-profile-panel [profile]="ds.profile" />
              }
              @case ('analytics') {
                <app-gold-analytics-panel />
              }
            }
          </section>

          @if (!wide()) {
            <aside class="card side">
              <div class="tabs">
                <button [class.on]="side() === 'chat'" (click)="side.set('chat')">Ask AI</button>
                <button [class.on]="side() === 'ideas'" (click)="side.set('ideas')">
                  Add columns{{ ideaCount() > 0 ? ' (' + ideaCount() + ')' : '' }}
                </button>
                <button [class.on]="side() === 'plan'" (click)="side.set('plan')">
                  Cleaning plan{{ store.dirty() ? ' · unsaved' : '' }}
                </button>
                <button [class.on]="side() === 'versions'" (click)="side.set('versions')">Past plans</button>
              </div>
              @switch (side()) {
                @case ('chat') {
                  <app-chat-panel />
                }
                @case ('ideas') {
                  <app-column-ideas />
                }
                @case ('plan') {
                  <app-plan-editor />
                }
                @case ('versions') {
                  <app-plan-versions />
                }
              }
            </aside>
          }
        </div>
      } @else {
        <div class="card center">
          <p>The preview could not be generated.</p>
          <button class="btn" (click)="store.runPreview()">Try again</button>
        </div>
      }
    }
  `,
})
export class WorkspacePage implements OnInit {
  readonly id = input.required<string>();

  protected readonly store = inject(WorkspaceStore);
  protected readonly downloadName = signal('');
  protected readonly tab = signal<'data' | 'findings' | 'text' | 'log' | 'columns' | 'analytics'>('findings');
  protected readonly side = signal<'chat' | 'ideas' | 'plan' | 'versions'>('plan');
  protected readonly wide = signal(false);

  constructor() {
    // "Go to row" in the Text tab opens the Data tab, where the grid scrolls to that row.
    effect(() => {
      if (this.store.pendingJump() !== null) {
        this.tab.set('data');
      }
    });
  }

  protected ideaCount(): number {
    return this.store.suggestions()?.suggestions.length ?? 0;
  }

  protected defaultDownloadName(filename: string): string {
    return `${filename.replace(/\.[^.]+$/, '')}_clean.csv`;
  }

  protected downloadFilename(filename: string): string {
    const entered = this.downloadName().trim();
    const value = entered || this.defaultDownloadName(filename);
    const safe = value.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').replace(/[. ]+$/, '');
    const name = safe || 'cleaned';
    return name.toLowerCase().endsWith('.csv') ? name : `${name}.csv`;
  }

  ngOnInit(): void {
    this.store.load(this.id());
  }
}