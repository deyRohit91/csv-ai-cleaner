import { Component } from '@angular/core';
import { RouterLink, RouterOutlet } from '@angular/router';

import { ToastContainer } from './shared/ui/toast-container';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, ToastContainer],
  template: `
    <header class="topbar">
      <a routerLink="/" class="brand" aria-label="Vantage Circle CSV AI Cleaner home">
        <img src="/vantage-circle-logo.webp" alt="Vantage Circle" />
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-product">
          <strong>CSV AI Cleaner</strong>
          <small>DATA QUALITY WORKSPACE</small>
        </span>
      </a>
      <span class="phase-pill"><span class="phase-dot"></span>Phase 1 · Rule-based cleaning</span>
    </header>
    <main class="page"><router-outlet /></main>
    <app-toast-container />
  `,
})
export class App {}