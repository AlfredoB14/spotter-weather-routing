import Chip from '@mui/material/Chip'
import { useQuery } from '@tanstack/react-query'

import { fetchHealth } from '../api/client'

export function BackendStatus() {
  const { isPending, isError } = useQuery({ queryKey: ['health'], queryFn: fetchHealth })

  if (isPending) return <Chip size="small" label="API: connecting…" />
  if (isError) return <Chip size="small" color="error" label="API: offline" />
  return <Chip size="small" color="success" label="API: online" />
}
