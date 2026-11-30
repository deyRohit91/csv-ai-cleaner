import { Routes } from '@angular/router';

import { UploadPage } from './features/upload/upload-page';

export const routes: Routes = [
  { path: '', pathMatch: 'full', component: UploadPage },
  {
    path: 'datasets/:id',
    loadComponent: () => import('./features/workspace/workspace-page').then((m) => m.WorkspacePage),
  },
  { path: '**', redirectTo: '' },
];