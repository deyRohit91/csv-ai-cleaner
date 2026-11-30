import { Component, ElementRef, computed, effect, inject, signal, viewChild } from '@angular/core';

import { WorkspaceStore } from '../workspace.store';

@Component({
  selector: 'app-chat-panel',
  template: `
    <div class="chat">
      @if (!store.aiEnabled()) {
        <div class="note rejected">
          AI is not configured. Add GROQ_API_KEY to backend/.env and restart the backend.
        </div>
      }

      <div class="chat-log" #log>
        @if (store.chat().length === 0) {
          <div class="chat-empty">
            <p><strong>Tell the AI what to change</strong></p>
            <p class="muted small">
              The AI updates your cleaning plan. Your original file stays unchanged until you choose
              “Apply changes to file”.
            </p>
          </div>
        }
        @for (m of store.chat(); track m.key) {
          <div class="msg" [attr.data-role]="m.role">
            <div class="bubble">{{ m.content }}</div>
            @if (m.role === 'assistant' && m.tokenUsage) {
              <div class="muted small">
                @if (m.tokenUsage.cached) {
                  Cached · 0 input · 0 output · 0 total tokens
                } @else {
                  Provider usage: {{ m.tokenUsage.input_tokens }} prompt tokens
                  (includes instructions, dataset context and history) ·
                  {{ m.tokenUsage.output_tokens }} completion tokens
                  @if (m.tokenUsage.reasoning_tokens) {
                    ({{ m.tokenUsage.reasoning_tokens }} reasoning)
                  } · {{ m.tokenUsage.total_tokens }} total
                }
              </div>
            }
            @if (m.applied.length) {
              <div class="note applied">
                @for (a of m.applied; track $index) {
                  <div>✓ {{ a }}</div>
                }
              </div>
              <div class="muted small">Plan updated. Preview and apply it to regenerate the cleaned CSV.</div>
            }
            @if (m.rejected.length) {
              <div class="note rejected">
                @for (r of m.rejected; track $index) {
                  <div>✕ {{ r }}</div>
                }
              </div>
            }
          </div>
        }
        @if (store.busy() === 'chat' || store.busy() === 'ai') {
          <div class="msg" data-role="assistant"><div class="bubble muted">Thinking…</div></div>
        }
      </div>

      <div class="chips">
        @for (c of chips; track c) {
          <button class="chip" [disabled]="disabled()" (click)="ask(c)">{{ c }}</button>
        }
      </div>

      <div class="chat-input">
        <textarea
          #area
          rows="2"
          placeholder="e.g. do not remove duplicate rows"
          [value]="text()"
          [disabled]="disabled()"
          (input)="text.set(area.value)"
          (keydown.enter)="onEnter($event)"
        ></textarea>
        <button class="btn btn-primary" [disabled]="disabled() || !text().trim()" (click)="send()">Send</button>
      </div>
      <div class="btn-row" style="margin-top: 0">
        <span class="muted small">Enter to send · Shift+Enter for a new line</span>
        <span class="spacer"></span>
        @if (store.chat().length > 0) {
          <button class="icon" (click)="store.clearChat()">Clear chat</button>
        }
      </div>
    </div>
  `,
})
export class ChatPanel {
  protected readonly store = inject(WorkspaceStore);
  protected readonly text = signal('');
  protected readonly disabled = computed(() => this.store.isBusy() || !this.store.aiEnabled());
  protected readonly chips = [
    'What does this plan do?',
    'Do not remove duplicate rows',
    'Fill missing numbers with the median',
    'Read the dates month first',
  ];

  private readonly log = viewChild<ElementRef<HTMLElement>>('log');

  constructor() {
    effect(() => {
      this.store.chat();
      this.store.busy();
      const el = this.log()?.nativeElement;
      if (el) {
        setTimeout(() => (el.scrollTop = el.scrollHeight), 0);
      }
    });
  }

  protected async send(): Promise<void> {
    const ok = await this.store.sendMessage(this.text());
    if (ok) {
      this.text.set('');
    }
  }

  protected async ask(question: string): Promise<void> {
    await this.store.sendMessage(question);
  }

  protected onEnter(event: Event): void {
    const e = event as KeyboardEvent;
    if (e.shiftKey) {
      return;
    }
    e.preventDefault();
    if (!this.disabled() && this.text().trim()) {
      this.send();
    }
  }
}