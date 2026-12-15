import type { ButtonHTMLAttributes, ReactNode } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary";
}

export function Button({
  variant = "primary",
  className = "",
  type = "button",
  ...rest
}: ButtonProps) {
  const variantClass =
    variant === "primary" ? "btn-prisma-primary" : "btn-prisma-secondary";
  return <button type={type} className={`${variantClass} ${className}`} {...rest} />;
}

interface BadgeProps {
  children: ReactNode;
  dotColor?: "cyan" | "neutral" | "amber" | "rose";
  className?: string;
}

export function Badge({ children, dotColor = "cyan", className = "" }: BadgeProps) {
  const dotClass =
    dotColor === "cyan"
      ? "bg-[#00BBCB]"
      : dotColor === "amber"
        ? "bg-amber-500"
        : dotColor === "rose"
          ? "bg-rose-500"
          : "bg-[#646567]";

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border border-[#E5E5E5] bg-[#F4F7F7] px-3 py-1 text-[13px] font-medium text-[#3A3B3C] ${className}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
      <span>{children}</span>
    </span>
  );
}

interface EmptyStateProps {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ icon, title, description, action }: EmptyStateProps) {
  return (
    <div className="surface-soft rounded-xl px-6 py-12 text-center">
      <span className="mx-auto inline-flex h-11 w-11 items-center justify-center rounded-lg border border-[#E5E5E5] bg-white text-[#151515]">
        {icon}
      </span>
      <h2 className="type-card-title mt-4">{title}</h2>
      <p className="mx-auto mt-2 max-w-md text-[15px] leading-[1.6] text-[#646567]">
        {description}
      </p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

