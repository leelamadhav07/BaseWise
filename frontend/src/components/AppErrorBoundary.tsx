import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface AppErrorBoundaryProps {
  children: ReactNode;
}

interface AppErrorBoundaryState {
  error: Error | null;
}

export class AppErrorBoundary extends Component<
  AppErrorBoundaryProps,
  AppErrorBoundaryState
> {
  state: AppErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): AppErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("BaseWise UI error:", error, info.componentStack);
  }

  private handleRetry = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (!error) {
      return this.props.children;
    }

    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F4F7F7] p-6">
        <div className="surface-hairline w-full max-w-lg rounded-2xl bg-white p-8">
          <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-rose-200 bg-rose-50 text-rose-600">
            <AlertTriangle className="h-5 w-5" strokeWidth={1.75} />
          </span>
          <h1 className="mt-4 font-display text-[20px] font-medium text-[#151515]">
            Something went wrong while rendering BaseWise
          </h1>
          <p className="mt-1.5 text-[14px] leading-[1.6] text-[#646567]">
            The page hit an unexpected error instead of failing silently. You can retry, or
            reload if the problem persists.
          </p>
          <pre className="mt-4 max-h-40 overflow-auto rounded-lg border border-[#E5E5E5] bg-[#FBFBFB] p-3 font-mono text-[12px] whitespace-pre-wrap text-[#3A3B3C]">
            {error.message || String(error)}
          </pre>
          <div className="mt-5 flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={this.handleRetry}
              className="btn-prisma-primary inline-flex items-center gap-1.5 px-4 py-2 text-[13px]"
            >
              <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Try again</span>
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="btn-prisma-secondary px-4 py-2 text-[13px]"
            >
              Reload page
            </button>
          </div>
        </div>
      </div>
    );
  }
}
