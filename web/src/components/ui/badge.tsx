import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        neutral:
          "bg-[var(--surface)] border-[var(--border)] text-[var(--text)]",
        muted:
          "bg-[var(--surface-2)] border-[var(--border)] text-[var(--muted)]",
        accent:
          "bg-[color-mix(in_srgb,var(--accent)_14%,var(--surface))] border-[var(--accent)] text-[var(--accent)] font-semibold",
        success:
          "bg-[color-mix(in_srgb,var(--success)_12%,var(--surface))] border-[color-mix(in_srgb,var(--success)_45%,var(--border))] text-[var(--success)]",
        warning:
          "bg-[color-mix(in_srgb,var(--warning)_14%,var(--surface))] border-[color-mix(in_srgb,var(--warning)_45%,var(--border))] text-[var(--warning)]",
        danger:
          "bg-[var(--danger-bg)] border-[var(--danger)] text-[var(--danger)]",
      },
    },
    defaultVariants: {
      variant: "neutral",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
