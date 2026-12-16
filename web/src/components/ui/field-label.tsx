import { HelpCircle } from "lucide-react";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

interface FieldLabelProps {
  htmlFor: string;
  label: string;
  help?: string;
}

export function FieldLabel({ htmlFor, label, help }: FieldLabelProps) {
  return (
    <div className="flex min-h-4 items-center gap-1">
      <label
        htmlFor={htmlFor}
        className="text-xs font-semibold leading-4 text-[var(--text)]"
      >
        {label}
      </label>
      {help && (
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              aria-label={`${label}说明`}
              className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]"
            >
              <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </TooltipTrigger>
          <TooltipContent>{help}</TooltipContent>
        </Tooltip>
      )}
    </div>
  );
}
