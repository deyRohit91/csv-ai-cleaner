import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { AnalyticsApi } from '../../core/api/analytics-api.service';
import { AiApi } from '../../core/api/ai-api.service';
import { ChatApi } from '../../core/api/chat-api.service';
import { ColumnsApi } from '../../core/api/columns-api.service';
import { DatasetApi } from '../../core/api/dataset-api.service';
import { FindingsApi } from '../../core/api/findings-api.service';
import { PlanApi } from '../../core/api/plan-api.service';
import { RunApi } from '../../core/api/run-api.service';
import type { ChatTokenUsage, PlanVersionInfo } from '../../core/models/ai.model';
import type { AppendStep, ColumnSuggestions } from '../../core/models/columns.model';
import type {
  GoldAggregateRequest,
  GoldAggregateResult,
  GoldBuildResult,
} from '../../core/models/analytics.model';
import type { DatasetDetail } from '../../core/models/dataset.model';
import type { Finding } from '../../core/models/finding.model';
import type { CleaningPlan, Step, StepType } from '../../core/models/plan.model';
import type { RunResult, RunStatus } from '../../core/models/report.model';
import { NotificationService } from '../../core/services/notification.service';

export type Busy =
  | 'idle'
  | 'saving'
  | 'previewing'
  | 'applying'
  | 'ai'
  | 'chat'
  | 'restoring'
  | 'suggest'
  | 'adding'
  | 'analytics';

export interface ChatItem {
  key: string;
  role: 'user' | 'assistant';
  content: string;
  planVersion: number | null;
  applied: string[];
  rejected: string[];
  tokenUsage: ChatTokenUsage | null;
}

function newStepId(): string {
  return 'u' + Math.random().toString(36).slice(2, 8);
}

@Injectable()
export class WorkspaceStore {
  private readonly datasetApi = inject(DatasetApi);
  private readonly analyticsApi = inject(AnalyticsApi);
  private readonly findingsApi = inject(FindingsApi);
  private readonly planApi = inject(PlanApi);
  private readonly runApi = inject(RunApi);
  private readonly aiApi = inject(AiApi);
  private readonly chatApi = inject(ChatApi);
  private readonly columnsApi = inject(ColumnsApi);
  private readonly notify = inject(NotificationService);
  private seq = 0;

  readonly id = signal('');
  readonly dataset = signal<DatasetDetail | null>(null);
  readonly findings = signal<Finding[]>([]);
  readonly findingsLoading = signal(false);
  readonly findingsFailed = signal(false);
  readonly savedPlan = signal<CleaningPlan | null>(null);
  readonly draft = signal<Step[]>([]);
  readonly result = signal<RunResult | null>(null);
  readonly runStatus = signal<RunStatus | null>(null);
  readonly goldBuild = signal<GoldBuildResult | null>(null);
  readonly goldQuery = signal<GoldAggregateResult | null>(null);
  readonly loading = signal(true);
  readonly loadFailed = signal(false);
  readonly busy = signal<Busy>('idle');

  readonly aiEnabled = signal(false);
  readonly aiModel = signal('');
  readonly aiSamplesEnabled = signal(false);
  readonly versions = signal<PlanVersionInfo[]>([]);
  readonly chat = signal<ChatItem[]>([]);

  /** The AI's column ideas, and the plan version they were made for. */
  readonly suggestions = signal<ColumnSuggestions | null>(null);
  readonly suggestedFor = signal(0);
  /** A row number that the Data tab should scroll to and highlight, then clear. */
  readonly pendingJump = signal<number | null>(null);

  readonly dirty = computed(
    () => JSON.stringify(this.draft()) !== JSON.stringify(this.savedPlan()?.steps ?? []),
  );
  readonly isCleaned = computed(() => this.dataset()?.status === 'cleaned');
  readonly noCleaningNeeded = computed(
    () => this.dataset()?.assessment?.verdict === 'clean' && this.draft().length === 0,
  );
  readonly planVersion = computed(() => this.savedPlan()?.version ?? 0);
  readonly rejectedDownloadUrl = computed(() => this.datasetApi.rejectedDownloadUrl(this.id()));
  readonly isBusy = computed(() => this.busy() !== 'idle');
  readonly suggestionsStale = computed(
    () => this.suggestions() !== null && this.suggestedFor() !== this.planVersion(),
  );

  downloadUrl(filename?: string): string {
    return this.datasetApi.downloadUrl(this.id(), filename);
  }

  // ---------- loading ----------
  async load(id: string): Promise<void> {
    this.id.set(id);
    this.loading.set(true);
    this.loadFailed.set(false);
    try {
      const [dataset, plan] = await Promise.all([
        firstValueFrom(this.datasetApi.get(id)),
        firstValueFrom(this.planApi.get(id)),
      ]);
      this.dataset.set(dataset);
      this.setPlan(plan);
      void this.loadFindings();
      void this.loadAiContext();
      const activeRun = await firstValueFrom(this.runApi.active(id));
      if (activeRun) {
        this.runStatus.set(activeRun);
        this.busy.set('applying');
        const result = await this.waitForRun(activeRun);
        if (result) {
          this.result.set(result);
          this.dataset.set(await firstValueFrom(this.datasetApi.get(id)));
        } else {
          await this.runPreview();
        }
      } else {
        this.runStatus.set(null);
        await this.runPreview();
      }
      this.goldBuild.set(await firstValueFrom(this.analyticsApi.status(id)));
    } catch {
      this.loadFailed.set(true);
    } finally {
      this.busy.set('idle');
      this.loading.set(false);
    }
  }

  private async loadAiContext(): Promise<void> {
    try {
      const [status, history] = await Promise.all([
        firstValueFrom(this.aiApi.status()),
        firstValueFrom(this.chatApi.history(this.id())),
      ]);
      this.aiEnabled.set(status.enabled);
      this.aiModel.set(status.model);
      this.aiSamplesEnabled.set(status.samples_enabled);
      this.chat.set(
        history.map(
          (m): ChatItem => ({
            key: `h${m.id}`,
            role: m.role === 'user' ? 'user' : 'assistant',
            content: m.content,
            planVersion: m.plan_version,
            applied: [],
            rejected: [],
            tokenUsage: m.token_usage,
          }),
        ),
      );
    } catch {
      // the error interceptor already showed a message
    }
  }

  async loadFindings(): Promise<void> {
    this.findingsLoading.set(true);
    this.findingsFailed.set(false);
    try {
      const response = await firstValueFrom(this.findingsApi.list(this.id()));
      this.findings.set(response.findings);
    } catch {
      this.findingsFailed.set(true);
    } finally {
      this.findingsLoading.set(false);
    }
  }

  async loadVersions(): Promise<void> {
    try {
      this.versions.set(await firstValueFrom(this.planApi.versions(this.id())));
    } catch {
      // the error interceptor already showed a message
    }
  }

  async runPreview(): Promise<boolean> {
    this.busy.set('previewing');
    try {
      this.result.set(await firstValueFrom(this.runApi.preview(this.id())));
      return true;
    } catch {
      return false;
    } finally {
      this.busy.set('idle');
    }
  }

  async buildGoldAnalytics(): Promise<void> {
    if (!this.isCleaned() || this.isBusy()) {
      return;
    }
    this.busy.set('analytics');
    try {
      this.goldBuild.set(await firstValueFrom(this.analyticsApi.build(this.id())));
      this.goldQuery.set(null);
      this.notify.success('DuckDB Gold table is ready for analysis');
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
  }

  async queryGoldAnalytics(request: GoldAggregateRequest): Promise<void> {
    if (!this.goldBuild() || this.isBusy()) {
      return;
    }
    this.busy.set('analytics');
    try {
      this.goldQuery.set(await firstValueFrom(this.analyticsApi.query(this.id(), request)));
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
  }

  // ---------- plan actions ----------
  async saveAndPreview(): Promise<void> {
    if (!(await this.persistDraft())) {
      return;
    }
    if (await this.runPreview()) {
      this.notify.success('Cleaning plan saved and preview updated');
    }
  }

  async apply(): Promise<void> {
    if (!(await this.persistDraft())) {
      return;
    }
    this.busy.set('applying');
    try {
      this.runStatus.set(null);
      const submitted = await firstValueFrom(this.runApi.submit(this.id()));
      this.runStatus.set(submitted);
      const result = await this.waitForRun(submitted);
      if (!result) {
        return;
      }
      this.result.set(result);
      this.dataset.set(await firstValueFrom(this.datasetApi.get(this.id())));
      this.goldBuild.set(null);
      this.goldQuery.set(null);
      this.notify.success(`Cleaned file ready: ${result.rows_after} rows, ${result.columns_after} columns`);
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
  }

  async regenerate(): Promise<void> {
    this.busy.set('saving');
    try {
      this.setPlan(await firstValueFrom(this.planApi.regenerate(this.id())));
    } catch {
      this.busy.set('idle');
      return;
    }
    this.busy.set('idle');
    await this.runPreview();
  }

  discard(): void {
    this.draft.set(structuredClone(this.savedPlan()?.steps ?? []));
  }

  /** Adds one step to the saved plan as a new version, then refreshes the preview. */
  async addStepNow(type: StepType, params: Record<string, unknown>, note: string): Promise<boolean> {
    return this.addStepsNow([{ type, params, reason: note }], note);
  }

  /** Adds several supported manual edits to one plan version, then refreshes the preview. */
  async addStepsNow(
    additions: AppendStep[],
    note: string,
  ): Promise<boolean> {
    const current = this.savedPlan();
    if (additions.length === 0 || !current || this.isBusy() || this.blockedByDraft()) {
      return false;
    }
    const steps: Step[] = [
      ...current.steps,
      ...additions.map((addition) => ({
        id: newStepId(),
        type: addition.type,
        params: addition.params,
        enabled: true,
        reason: addition.reason ?? note,
      })),
    ];
    this.busy.set('saving');
    try {
      const saved = await firstValueFrom(
        this.planApi.save(this.id(), { version: current.version, steps }, note),
      );
      this.setPlan(saved);
    } catch {
      return false;
    } finally {
      this.busy.set('idle');
    }
    await this.runPreview();
    const successMessage =
      additions.length === 1 && additions[0].reason === note
        ? `${note} added to the cleaning plan`
        : `${additions.length} edit${additions.length === 1 ? '' : 's'} added to the cleaning plan`;
    this.notify.success(successMessage);
    return true;
  }

  // ---------- new columns ----------
  /** Asks the AI which new columns would help. Nothing is changed until the user adds some. */
  async askForColumns(): Promise<void> {
    if (this.isBusy() || this.blockedByDraft()) {
      return;
    }
    this.busy.set('suggest');
    try {
      const result = await firstValueFrom(this.columnsApi.suggest(this.id()));
      this.suggestions.set(result);
      this.suggestedFor.set(this.planVersion());
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
  }

  /** Adds steps that create new columns to the end of the plan, as one new version. */
  async addColumns(steps: AppendStep[], note: string, ideaKeys: string[]): Promise<boolean> {
    if (steps.length === 0 || this.isBusy() || this.blockedByDraft()) {
      return false;
    }
    this.busy.set('adding');
    try {
      this.setPlan(await firstValueFrom(this.columnsApi.add(this.id(), steps, note)));
    } catch {
      return false;
    } finally {
      this.busy.set('idle');
    }
    const used = new Set(ideaKeys);
    this.suggestions.update((s) =>
      s ? { ...s, suggestions: s.suggestions.filter((x) => !used.has(x.key)) } : s,
    );
    this.suggestedFor.set(this.planVersion());
    await this.runPreview();
    this.notify.success(`${note} added to the cleaning plan`);
    return true;
  }

  requestJump(row: number): void {
    this.pendingJump.set(row);
  }

  // ---------- AI ----------
  async buildWithAi(): Promise<void> {
    if (this.isBusy() || this.blockedByDraft()) {
      return;
    }
    this.busy.set('ai');
    let ok = false;
    try {
      const result = await firstValueFrom(this.aiApi.buildPlan(this.id()));
      this.setPlan(result.plan);
      this.addChat({
        role: 'assistant',
        content: result.summary,
        planVersion: result.plan.version,
        applied: [`Built a new plan with ${result.plan.steps.length} steps`],
        rejected: result.warnings,
      });
      ok = true;
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
    if (ok) {
      await this.runPreview();
    }
  }

  async sendMessage(text: string): Promise<boolean> {
    const message = text.trim();
    if (!message || this.isBusy() || this.blockedByDraft()) {
      return false;
    }
    const pendingKey = this.addChat({ role: 'user', content: message });
    this.busy.set('chat');
    let changed = false;
    try {
      const response = await firstValueFrom(this.chatApi.send(this.id(), message));
      this.addChat({
        role: 'assistant',
        content: response.reply,
        planVersion: response.plan.version,
        applied: response.applied,
        rejected: response.rejected,
        tokenUsage: response.token_usage,
      });
      if (response.changed) {
        this.setPlan(response.plan);
        changed = true;
      }
    } catch {
      this.chat.update((list) => list.filter((m) => m.key !== pendingKey));
      return false;
    } finally {
      this.busy.set('idle');
    }
    if (changed) {
      await this.runPreview();
    }
    return true;
  }

  async clearChat(): Promise<void> {
    try {
      await firstValueFrom(this.chatApi.clear(this.id()));
      this.chat.set([]);
    } catch {
      // the error interceptor already showed a message
    }
  }

  async restoreVersion(version: number): Promise<void> {
    if (this.isBusy() || this.blockedByDraft()) {
      return;
    }
    this.busy.set('restoring');
    let ok = false;
    try {
      this.setPlan(await firstValueFrom(this.planApi.restore(this.id(), version)));
      ok = true;
    } catch {
      // the error interceptor already showed a message
    } finally {
      this.busy.set('idle');
    }
    if (ok) {
      await this.runPreview();
      this.notify.success('Earlier cleaning plan restored');
    }
  }

  // ---------- draft editing ----------
  toggle(stepId: string): void {
    this.draft.update((steps) => steps.map((s) => (s.id === stepId ? { ...s, enabled: !s.enabled } : s)));
  }

  move(stepId: string, delta: -1 | 1): void {
    const steps = [...this.draft()];
    const from = steps.findIndex((s) => s.id === stepId);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= steps.length) {
      return;
    }
    [steps[from], steps[to]] = [steps[to], steps[from]];
    this.draft.set(steps);
  }

  remove(stepId: string): void {
    this.draft.update((steps) => steps.filter((s) => s.id !== stepId));
  }

  add(type: StepType, params: Record<string, unknown>): void {
    this.draft.update((steps) => [
      ...steps,
      { id: newStepId(), type, params, enabled: true, reason: 'Added manually' },
    ]);
  }

  // ---------- internals ----------
  private blockedByDraft(): boolean {
    if (!this.dirty()) {
      return false;
    }
    this.notify.info('Save or discard your unsaved plan changes first.');
    return true;
  }

  private addChat(
    item: Pick<ChatItem, 'role' | 'content'> &
      Partial<Pick<ChatItem, 'planVersion' | 'applied' | 'rejected' | 'tokenUsage'>>,
  ): string {
    const key = `c${++this.seq}`;
    this.chat.update((list) => [
      ...list,
      {
        key,
        role: item.role,
        content: item.content,
        planVersion: item.planVersion ?? null,
        applied: item.applied ?? [],
        rejected: item.rejected ?? [],
        tokenUsage: item.tokenUsage ?? null,
      },
    ]);
    return key;
  }

  private async persistDraft(): Promise<boolean> {
    if (!this.dirty()) {
      return true;
    }
    this.busy.set('saving');
    try {
      const saved = await firstValueFrom(
        this.planApi.save(this.id(), { version: this.planVersion(), steps: this.draft() }),
      );
      this.setPlan(saved);
      return true;
    } catch {
      return false;
    } finally {
      this.busy.set('idle');
    }
  }

  private async waitForRun(initial: RunStatus): Promise<RunResult | null> {
    let status = initial;
    while (status.status === 'queued' || status.status === 'running') {
      await new Promise<void>((resolve) => setTimeout(resolve, 750));
      status = await firstValueFrom(this.runApi.status(this.id(), status.id));
      this.runStatus.set(status);
    }
    if (status.status === 'succeeded' && status.result) {
      return status.result;
    }
    this.notify.error(status.error_message ?? 'The cleaning run failed.');
    return null;
  }

  private setPlan(plan: CleaningPlan): void {
    this.savedPlan.set(plan);
    this.draft.set(structuredClone(plan.steps));
    void this.loadVersions();
  }
}