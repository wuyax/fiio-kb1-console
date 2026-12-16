import { RotateCcw, Save } from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";

interface UnsavedChangesBarProps {
  dirty: boolean;
  isSaving: boolean;
  onSave: () => void;
  onDiscard: () => void;
}

export function UnsavedChangesBar({
  dirty,
  isSaving,
  onSave,
  onDiscard,
}: UnsavedChangesBarProps) {
  if (!dirty) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-4 bottom-4 z-40 sm:inset-x-auto sm:left-1/2 sm:bottom-5 sm:-translate-x-1/2 sm:max-w-[calc(100vw-2rem)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[color-mix(in_srgb,var(--accent)_45%,var(--border))] bg-[color-mix(in_srgb,var(--surface)_92%,transparent)] px-4 py-2.5 shadow-[0_12px_32px_rgba(0,0,0,0.18)] backdrop-blur-md">
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="h-2 w-2 shrink-0 rounded-full bg-[var(--accent)]"
          />
          <span className="text-xs font-medium whitespace-nowrap text-[var(--text)]">
            有未保存修改
          </span>
        </div>

        <div className="flex items-center gap-2">
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button variant="ghost" size="sm">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                放弃修改
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogTitle>确认放弃未保存的修改？</AlertDialogTitle>
              <AlertDialogDescription>
                将恢复到上次保存到 keymap.yaml 的配置，当前未保存的键位与灯效更改会丢失。
              </AlertDialogDescription>
              <AlertDialogFooter>
                <AlertDialogCancel>继续编辑</AlertDialogCancel>
                <AlertDialogAction onClick={onDiscard}>
                  确认放弃
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>

          <Button
            variant="default"
            size="sm"
            disabled={isSaving}
            onClick={onSave}
          >
            <Save className="h-3.5 w-3.5" aria-hidden="true" />
            {isSaving ? "保存中…" : "保存并热重载"}
          </Button>
        </div>
      </div>
    </div>
  );
}
