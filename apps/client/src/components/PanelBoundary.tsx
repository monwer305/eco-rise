// An error boundary per panel: if one part of a screen crashes, the rest stays usable and the
// broken part offers a retry.
import { Notice } from "@ecorise/ui";
import { Component, type ReactNode } from "react";

interface Props {
  children: ReactNode;
  /** What the panel shows, for the message ("the shared numbers"). */
  what: string;
}

interface State {
  failed: boolean;
}

export class PanelBoundary extends Component<Props, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override render() {
    if (this.state.failed) {
      return (
        <Notice
          tone="danger"
          message={`Something went wrong showing ${this.props.what}.`}
          action={{
            label: "Try again",
            onPress: () => {
              this.setState({ failed: false });
            },
          }}
        />
      );
    }
    return this.props.children;
  }
}
