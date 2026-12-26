import { useQuery } from '@tanstack/react-query'
import { Link as RouterLink } from 'react-router-dom'
import { authorPath } from '../../app/pageRoutes'
import { ratingFormat } from '../authors/authorRating'
import {
  Alert, Button, Container, Link, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Typography,
} from '@mui/material'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { useAuth } from '../auth/authContext'
import { fetchTopAuthors } from './reportsApi'

export function TopAuthorsPage() {
  const { client } = useAuth()
  const authors = useQuery({
    queryKey: ['authors-top'],
    queryFn: ({ signal }) => fetchTopAuthors(client, signal),
  })

  return <div className="angler-page">
    <SiteHeader />
    <Container component="main" id="main" maxWidth="md" sx={{ py: { xs: 4, md: 8 } }}>
      <Stack spacing={3}>
        <Typography component="h1" variant="h4">Najbolje ocenjeni autori</Typography>
        {authors.isPending && <Typography role="status">Učitavanje autora…</Typography>}
        {authors.isError && <Alert severity="error" action={
          <Button color="inherit" onClick={() => void authors.refetch()}>Pokušaj ponovo</Button>
        }>{authors.error.message}</Alert>}
        {authors.isSuccess && (authors.data.length === 0
          ? <Alert severity="info">Još nema ocenjenih autora.</Alert>
          : <TableContainer sx={{ bgcolor: 'background.paper' }}><Table
            aria-label="Najbolje ocenjeni autori"
            sx={{
              '& .MuiTableCell-root': { borderColor: 'text.secondary', px: { xs: 1, sm: 2 } },
              '& .MuiTableCell-head': { bgcolor: 'primary.dark', color: 'primary.contrastText' },
              '& th[scope="row"]': { overflowWrap: 'anywhere' },
            }}
          >
            <TableHead><TableRow>
              <TableCell scope="col">Rang</TableCell>
              <TableCell scope="col">Autor</TableCell>
              <TableCell scope="col" align="right">Prosečna ocena</TableCell>
              <TableCell scope="col" align="right">Ocenjene lokacije</TableCell>
            </TableRow></TableHead>
            <TableBody>{authors.data.map((author, index) => <TableRow key={author.id}>
              <TableCell>{index + 1}</TableCell>
              <TableCell component="th" scope="row">
                <Link component={RouterLink} to={authorPath(author.id)} color="primary.dark">
                  {author.first_name} {author.last_name}
                </Link>
              </TableCell>
              <TableCell align="right">{ratingFormat.format(author.average_rating)}</TableCell>
              <TableCell align="right">{author.rated_location_count}</TableCell>
            </TableRow>)}</TableBody>
          </Table></TableContainer>)}
      </Stack>
    </Container>
    <SiteFooter />
  </div>
}
