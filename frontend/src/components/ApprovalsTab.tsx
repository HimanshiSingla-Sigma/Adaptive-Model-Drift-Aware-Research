import React from 'react';
import { DecisionCenter } from './DecisionCenter';

interface ApprovalsTabProps {
  projectId?: string;
}

/** The "Approvals" navigation item: renders the Decision Center for the active project. */
export const ApprovalsTab: React.FC<ApprovalsTabProps> = ({ projectId }) => <DecisionCenter projectId={projectId} />;
