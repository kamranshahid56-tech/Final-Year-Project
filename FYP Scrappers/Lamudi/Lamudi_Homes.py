import requests
import json
import re
from bs4 import BeautifulSoup
import time
from urllib.parse import urljoin
import os
import math
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

class LamudiHomesSaleScraper:
    def __init__(self):
        self.base_url = "https://www.lamudi.pk"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        self.lock = threading.Lock()
        self.all_properties = []
        self.per_page = 25
        
    def build_url(self, city_name: str, city_num: str, page_num: int) -> str:
        city_slug = city_name.strip().lower()
        return f"{self.base_url}/search/{city_slug}/homes-for-sale-{city_num}/?page={page_num}"

    def get_page_data(self, city_name, city_num, page_num=1):
        """Fetch page HTML for Lamudi homes-for-sale listings"""
        url = self.build_url(city_name, city_num, page_num)
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            print(f"Error fetching page {page_num}: {e}")
            return None
    
    def extract_next_data(self, html_content):
        """Extract Next.js __NEXT_DATA__ JSON payload from Lamudi page"""
        soup = BeautifulSoup(html_content, 'html.parser')
        script = soup.find('script', id='__NEXT_DATA__', type='application/json')
        if not script or not script.string:
            return None
        try:
            return json.loads(script.string)
        except json.JSONDecodeError:
            return None
    
    def extract_properties_from_next_hits(self, next_data):
        """Extract property list from __NEXT_DATA__ hits array"""
        if not next_data:
            return []

        # Try to find the hits array anywhere in the JSON
        hits_list = []

        def dig(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k == 'hits' and isinstance(v, list):
                        hits_list.extend(v)
                    else:
                        dig(v)
            elif isinstance(obj, list):
                for v in obj:
                    dig(v)

        dig(next_data)

        properties = []
        for hit in hits_list:
            try:
                property_id = hit.get('id')
                price = hit.get('price')
                title = hit.get('title', '')

                # Beds/Baths/Area
                beds = hit.get('rooms', '')
                baths = hit.get('baths', '')
                area_sq_m = hit.get('area', '')

                # Location - try to join level 3 and 2 names like "Area, City"
                location_parts = []
                for loc in hit.get('location', []) or []:
                    if loc.get('level') in (3, 2):
                        name = loc.get('name')
                        if name:
                            location_parts.append(name)
                location = ', '.join([p for p in location_parts if p])

                # Link - use slug or link if provided
                link = hit.get('link')
                if not link:
                    slug = hit.get('slug') or hit.get('externalID')
                    if slug:
                        link = f"{self.base_url}/{slug}"

                # Image
                image_url = ''
                cover_photo = hit.get('coverPhoto') or {}
                if isinstance(cover_photo, dict) and cover_photo.get('url'):
                    image_url = f"@{cover_photo['url']}"

                properties.append({
                    'ID': property_id,
                    'Price': price,
                    'Type': 'Homes',
                    'Subtype': 'Houses',
                    'Area Size': area_sq_m,
                    'Area Unit': 'sqm',
                    'Custom Title': title,
                    'Beds': beds,
                    'Baths': baths,
                    'Area Name': location,
                    'Images': [image_url] if image_url else [],
                    'Name of POC': hit.get('contactName', ''),
                    'Number of POC': (hit.get('phoneNumber') or {}).get('mobile', ''),
                    'Link': link,
                    'Latitude': (hit.get('geography') or {}).get('lat', ''),
                    'Longitude': (hit.get('geography') or {}).get('lng', '')
                })
            except Exception as e:
                print(f"Error processing hit: {e}")
                continue

        return properties
    
    def extract_total_pages(self, html_content):
        """Extract total number of pages from Lamudi pagination and/or __NEXT_DATA__"""
        soup = BeautifulSoup(html_content, 'html.parser')

        # Prefer Next data if it exposes total/nbHits
        next_data = self.extract_next_data(html_content)
        if next_data:
            totals = []

            def dig(d):
                if isinstance(d, dict):
                    for k, v in d.items():
                        if k in ('nbHits', 'total', 'totalResults', 'totalCount') and isinstance(v, int):
                            totals.append(v)
                        else:
                            dig(v)
                elif isinstance(d, list):
                    for v in d:
                        dig(v)

            dig(next_data)
            if totals:
                total_hits = max(totals)
                return max(1, math.ceil(total_hits / self.per_page))

        # Fallback to pagination UL parsing
        ul = soup.find('ul', class_=re.compile(r"\brc-pagination\b"))
        if not ul:
            return 1

        max_page = 1
        for li in ul.find_all('li', class_=re.compile(r"\brc-pagination-item\b")):
            classes = li.get('class', [])
            # Skip jump elements
            if any('jump' in c for c in classes):
                continue

            # Title attribute numeric
            title = li.get('title', '').strip()
            if title.isdigit():
                max_page = max(max_page, int(title))
                continue

            # Anchor text numeric
            a = li.find('a')
            if a:
                txt = a.get_text(strip=True)
                if txt.isdigit():
                    max_page = max(max_page, int(txt))
                    continue

            # Class suffix rc-pagination-item-75
            joined = ' '.join(classes)
            m = re.search(r"rc-pagination-item-(\d+)", joined)
            if m:
                max_page = max(max_page, int(m.group(1)))

        return max_page if max_page > 0 else 1
    
    def read_city_data(self):
        """Read city data for Lamudi from CSV file"""
        try:
            csv_path = 'Lamudi/cities.csv'
            if os.path.exists(csv_path):
                df = pd.read_csv(csv_path)
                return df[['City', 'Number']].values.tolist()
            else:
                return [['multan', '15']]
        except Exception as e:
            print(f"Error reading CSV file: {e}")
            return [['multan', '15']]
    
    def format_image_url(self, image_url):
        """Format Zameen image URL"""
        if not image_url:
            return ""
        
        # Zameen images are already full URLs, just add @ prefix
        return f"@{image_url}"
    
    def convert_sqft_to_marla(self, sqft):
        """Convert square feet to marla (1 marla = 272.25 sqft)"""
        if not sqft or sqft == 0:
            return 0
        return round(sqft / 272.25, 2)
    
    def extract_properties(self, html_content):
        """Extract properties using __NEXT_DATA__ payload."""
        next_data = self.extract_next_data(html_content)
        return self.extract_properties_from_next_hits(next_data)
    
    def scrape_page(self, city_name, city_num, page_num=1):
        """Scrape a single page of Lamudi homes-for-sale listings"""
        print(f"Scraping {city_name}-{city_num} page {page_num}...")
        
        html_content = self.get_page_data(city_name, city_num, page_num)
        if not html_content:
            return []
        
        properties = self.extract_properties(html_content)
        print(f"Found {len(properties)} properties on {city_name}-{city_num} page {page_num}")
        return properties
    
    def scrape_city_pages(self, city_name, city_num):
        """Scrape all pages for a specific city"""
        print(f"Starting to scrape {city_name}-{city_num}...")
        
        html_content = self.get_page_data(city_name, city_num, 1)
        if not html_content:
            print(f"Failed to get first page for {city_name}-{city_num}")
            return []
        
        total_pages = self.extract_total_pages(html_content)
        print(f"Found {total_pages} pages for {city_name}-{city_num}")
        
        city_properties = []
        
        # Scrape all pages for this city
        for page_num in range(1, total_pages + 1):
            try:
                page_properties = self.scrape_page(city_name, city_num, page_num)
                city_properties.extend(page_properties)
                time.sleep(1)  # Be respectful to the server
            except Exception as e:
                print(f"Error scraping {city_name}-{city_num} page {page_num}: {e}")
                continue
        
        print(f"Completed {city_name}-{city_num}: {len(city_properties)} properties")
        return city_properties
    
    def scrape_page_worker(self, city_name, city_num, page_num):
        """Worker function for multi-threading"""
        try:
            properties = self.scrape_page(city_name, city_num, page_num)
            with self.lock:
                self.all_properties.extend(properties)
            return f"{city_name}-{city_num} page {page_num}: {len(properties)} properties"
        except Exception as e:
            return f"Error in {city_name}-{city_num} page {page_num}: {e}"
    
    def scrape_all_cities_multi_threaded(self, max_workers=10):
        """Scrape all cities using multi-threading"""
        city_data_list = self.read_city_data()
        if not city_data_list:
            print("No city data found in CSV file")
            return []
        
        print(f"Found {len(city_data_list)} cities to scrape")
        
        # Create a list of all tasks (city_name, city_num, page) combinations
        tasks = []
        for city_name, city_num in city_data_list:
            # Get total pages for each city
            html_content = self.get_page_data(city_name, city_num, 1)
            if html_content:
                total_pages = self.extract_total_pages(html_content)
                print(f"{city_name}-{city_num}: {total_pages} pages")
                for page_num in range(1, total_pages + 1):
                    tasks.append((city_name, city_num, page_num))
            else:
                print(f"Failed to get first page for {city_name}-{city_num}")
        
        print(f"Total tasks: {len(tasks)}")
        
        # Execute tasks with multi-threading
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_task = {
                executor.submit(self.scrape_page_worker, city_name, city_num, page_num): (city_name, city_num, page_num)
                for city_name, city_num, page_num in tasks
            }
            
            # Process completed tasks
            completed = 0
            for future in as_completed(future_to_task):
                city_name, city_num, page_num = future_to_task[future]
                try:
                    result = future.result()
                    completed += 1
                    print(f"[{completed}/{len(tasks)}] {result}")
                except Exception as e:
                    print(f"Task failed for {city_name}-{city_num} page {page_num}: {e}")
        
        print(f"Scraping completed. Total properties: {len(self.all_properties)}")
        return self.all_properties
    
    def debug_json_structure(self, data, max_depth=3, current_depth=0):
        """Debug function to explore JSON structure"""
        if current_depth >= max_depth:
            return
        
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, (dict, list)):
                    print(f"{'  ' * current_depth}{key}: {type(value).__name__}")
                    if isinstance(value, list) and len(value) > 0:
                        print(f"{'  ' * (current_depth + 1)}Length: {len(value)}")
                        if len(value) > 0:
                            print(f"{'  ' * (current_depth + 1)}First item type: {type(value[0]).__name__}")
                    self.debug_json_structure(value, max_depth, current_depth + 1)
                else:
                    print(f"{'  ' * current_depth}{key}: {type(value).__name__} = {str(value)[:100]}")
        elif isinstance(data, list) and len(data) > 0:
            print(f"{'  ' * current_depth}List with {len(data)} items")
            if len(data) > 0:
                print(f"{'  ' * (current_depth + 1)}First item: {type(data[0]).__name__}")
                self.debug_json_structure(data[0], max_depth, current_depth + 1)
    
    def save_to_json(self, data, filename="house_sale.json"):
        """Save scraped data to JSON file"""
        # Ensure Lamudi/Data directory exists
        data_dir = "Lamudi/Data"
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
        
        filepath = os.path.join(data_dir, filename)
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print(f"Data saved to {filepath}")
        except Exception as e:
            print(f"Error saving data: {e}")
    
    def run(self, use_multi_threading=True, max_workers=10):
        """Run the scraper for all cities"""
        print(f"Starting Lamudi homes sale scraper with multi-threading: {use_multi_threading}")
        
        if use_multi_threading:
            # Scrape all cities using multi-threading
            properties = self.scrape_all_cities_multi_threaded(max_workers)
        else:
            # Scrape cities sequentially
            city_data_list = self.read_city_data()
            properties = []
            for city_name, city_num in city_data_list:
                city_properties = self.scrape_city_pages(city_name, city_num)
                properties.extend(city_properties)
        
        if properties:
            # Save to JSON
            self.save_to_json(properties)
            print(f"Successfully scraped {len(properties)} properties from all cities")
        else:
            print("No properties found")
        
        return properties

def main():
    """Main function to run the scraper"""
    scraper = LamudiHomesSaleScraper()
    
    # Scrape all cities with multi-threading
    properties = scraper.run(use_multi_threading=True, max_workers=10)
    
    if properties:
        print(f"\nSample property data:")
        print(json.dumps(properties[0], indent=2))
        print(f"\nTotal properties scraped: {len(properties)}")
    else:
        print("No properties were scraped")

if __name__ == "__main__":
    main()
