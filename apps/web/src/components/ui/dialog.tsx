"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

/** Modal built on the native element, which provides focus trapping and Escape. */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-panel bg-surface p-6 text-body shadow-overlay"
    >
      <h2 id={titleId} className="mb-4 text-lg">
        {title}
      </h2>
      {children}
    </dialog>
  );
}
