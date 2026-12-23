interface ToastProps {
  message: string | null;
  onDismiss: () => void;
}

export function Toast({ message, onDismiss }: ToastProps) {
  if (message === null || message.length === 0) {
    return null;
  }
  return (
    <div className="toast" role="status" aria-live="polite" data-testid="policy-toast">
      <p>{message}</p>
      <button type="button" onClick={onDismiss}>
        닫기
      </button>
    </div>
  );
}
