"use client";

import { Icon } from "@/components/ui";

export type Preview = { url: string; title: string; isImage: boolean };

/** Object URL for a file the user picked; revoked when the preview closes. */
export const previewFile = (file: File): Preview => ({
  url: URL.createObjectURL(file),
  title: file.name,
  isImage: file.type.startsWith("image/"),
});

export function PreviewDialog({
  preview,
  onClose,
}: {
  preview: Preview;
  onClose: () => void;
}) {
  function closed() {
    if (preview.url.startsWith("blob:")) URL.revokeObjectURL(preview.url);
    onClose();
  }
  return (
    <dialog
      aria-label={`Preview of ${preview.title}`}
      className="m-auto h-[90vh] w-[min(56rem,95vw)] overflow-hidden rounded-2xl p-0 shadow-2xl backdrop:bg-slate-900/60"
      onClick={(event) => {
        // A click on the dialog element itself is a click on the backdrop.
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
      onClose={closed}
      ref={(node) => {
        if (node && !node.open) node.showModal();
      }}
    >
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <h2 className="truncate text-sm font-semibold text-slate-900">
            {preview.title}
          </h2>
          <div className="flex shrink-0 gap-2">
            <a
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
              href={preview.url}
              rel="noreferrer"
              target="_blank"
            >
              Open in new tab
            </a>
            <form method="dialog">
              <button
                aria-label="Close preview"
                className="rounded-lg border border-slate-300 p-2 hover:bg-slate-50"
              >
                <Icon name="cross" />
              </button>
            </form>
          </div>
        </div>
        {preview.isImage ? (
          <div className="min-h-0 flex-1 overflow-auto bg-slate-100 p-4">
            {/* eslint-disable-next-line @next/next/no-img-element -- local object URL */}
            <img alt={preview.title} className="mx-auto" src={preview.url} />
          </div>
        ) : (
          <iframe
            className="min-h-0 flex-1 bg-slate-100"
            src={`${preview.url}#navpanes=0&view=FitH`}
            title={preview.title}
          />
        )}
      </div>
    </dialog>
  );
}
