import { Component, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div id="error">
          UI crash: {this.state.error.message}
          <br />
          <button onClick={() => { this.setState({ error: null }); location.reload(); }}>reload</button>
        </div>
      );
    }
    return this.props.children;
  }
}
