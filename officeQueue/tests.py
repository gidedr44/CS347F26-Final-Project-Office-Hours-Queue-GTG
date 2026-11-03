from django.test import TestCase


class IndexViewTests(TestCase):
    def test_index_page_renders(self):
        response = self.client.get('/officeQueue/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Office Hours Queue Home')
