import { useQuery } from '@tanstack/react-query'
import { Link as RouterLink } from 'react-router-dom'
import { authorPath } from '../../app/pageRoutes'
import { ratingFormat } from '../authors/authorRating'
import {
  Alert, Button, Container, Link, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Typography,
} from '@mui/material'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { PageHeader } from '../../shared/layout/ContentHeading'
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
        <PageHeader
          eyebrow="Iskustva zajednice"
          title={<>Najbolje ocenjeni <em>autori</em></>}
          description="Upoznaj autore čije lokacije zajednica najviše ceni."
        />
        {authors.isPending && <Typography role="status">Učitavanje autora…</Typography>}
        {authors.isError && <Alert severity="error" action={
          <Button color="inherit" onClick={() => void authors.refetch()}>Pokušaj ponovo</Button>
        }>{authors.error.message}</Alert>}
        {authors.isSuccess && (authors.data.length === 0
          ? <Alert severity="info">Još nema ocenjenih autora.</Alert>
          : <TableContainer sx={{ bgcolor: 'background.paper', border: 1, borderColor: 'divider', borderRadius: 4 }}><Table
            aria-label="Najbolje ocenjeni autori"
            sx={{
              '& .MuiTableCell-root': { borderColor: 'divider', px: { xs: 1.5, sm: 3 }, py: 2 },
              '& .MuiTableCell-head': { bgcolor: 'primary.main', color: 'primary.contrastText', fontWeight: 700 },
              '& th[scope="row"]': { overflowWrap: 'anywhere' },
              '& .MuiTableBody-root .MuiTableRow-root:hover': { bgcolor: 'action.hover' },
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
