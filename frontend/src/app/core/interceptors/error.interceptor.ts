import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, throwError } from 'rxjs';

import { NotificationService } from '../services/notification.service';

export const errorInterceptor: HttpInterceptorFn = (req, next) => {
  const notifications = inject(NotificationService);
  return next(req).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse) {
        if (err.status === 0) {
          notifications.error('Cannot reach the backend. Is it running on port 8000?');
        } else {
          notifications.error(err.error?.error?.message ?? `Request failed (${err.status})`);
        }
      }
      return throwError(() => err);
    }),
  );
};