import requests
import json
import re
from bs4 import BeautifulSoup
import time
from urllib.parse import urljoin, urlparse
import os
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

class GraanaCommercialRentScraper:
    def __init__(self):
        self.base_url = "https://www.graana.com"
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
        
    def get_page_data(self, city_data, page_num=1):
        """Fetch page data from Graana commercial rent listings"""
        url = f"https://www.graana.com/rent/commercial-properties-rent-{city_data}/?page={page_num}"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            print(f"Error fetching page {page_num}: {e}")
            return None
    
    def extract_next_data(self, html_content):
        """Extract __NEXT_DATA__ script content"""
        soup = BeautifulSoup(html_content, 'html.parser')
        script_tag = soup.find('script', {'id': '__NEXT_DATA__'})
        
        if script_tag:
            try:
                return json.loads(script_tag.string)
            except json.JSONDecodeError as e:
                print(f"Error parsing JSON data: {e}")
                return None
        return None
    
    def extract_property_links(self, html_content):
        """Extract property links from HTML structure"""
        soup = BeautifulSoup(html_content, 'html.parser')
        links = []
        
        # Find all property links in the format /property/...
        property_links = soup.find_all('a', href=re.compile(r'/property/'))
        
        for link in property_links:
            href = link.get('href')
            if href and href.startswith('/property/'):
                full_url = urljoin(self.base_url, href)
                # Extract property ID from URL for better matching
                # URL format: /property/8-marla-residential-plot-sale-bhara-kahu-islamabad-1485673/
                property_id_match = re.search(r'-(\d+)/?$', href)
                if property_id_match:
                    property_id = int(property_id_match.group(1))
                    links.append((property_id, full_url))
                else:
                    links.append((None, full_url))
        
        return links
    
    def extract_total_pages(self, html_content):
        """Extract total number of pages from pagination"""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Method 1: Extract from __NEXT_DATA__ JSON (most reliable)
        next_data_script = soup.find('script', {'id': '__NEXT_DATA__'})
        if next_data_script:
            try:
                import json
                next_data = json.loads(next_data_script.string)
                
                # Look for propertiesCount and pageSize in the JSON
                if 'props' in next_data and 'pageProps' in next_data['props']:
                    page_props = next_data['props']['pageProps']
                    
                    # Get total properties count
                    total_properties = page_props.get('propertiesCount', 0)
                    
                    # Get page size from filter
                    page_size = 30  # Default page size
                    if 'initialState' in page_props and 'filter' in page_props['initialState']:
                        filter_data = page_props['initialState']['filter']
                        if 'filter' in filter_data and 'pageSize' in filter_data['filter']:
                            page_size = filter_data['filter']['pageSize']
                    
                    if total_properties > 0 and page_size > 0:
                        import math
                        total_pages = math.ceil(total_properties / page_size)
                        print(f"Calculated total pages: {total_pages} (from {total_properties} properties, {page_size} per page)")
                        return total_pages
                        
            except Exception as e:
                print(f"Error parsing __NEXT_DATA__: {e}")
        
        # Method 2: Look for pagination text like "Page 1 of 6"
        pagination_text = soup.find(string=re.compile(r'Page \d+ of \d+'))
        if pagination_text:
            match = re.search(r'Page \d+ of (\d+)', pagination_text)
            if match:
                return int(match.group(1))
        
        # Method 3: Look for pagination links (traditional method)
        pagination_links = soup.find_all('a', href=re.compile(r'page=\d+'))
        if pagination_links:
            max_page = 1
            for link in pagination_links:
                href = link.get('href', '')
                page_match = re.search(r'page=(\d+)', href)
                if page_match:
                    page_num = int(page_match.group(1))
                    max_page = max(max_page, page_num)
            return max_page
        
        return 1  # Default to 1 page if no pagination found
    
    def read_city_data(self):
        """Read city data from Excel file"""
        try:
            df = pd.read_excel('Graana/Granna.xlsx')
            return df['Url'].tolist()
        except Exception as e:
            print(f"Error reading Excel file: {e}")
            return []
    
    def format_image_url(self, relative_url):
        """Convert relative image URL to full Graana image URL"""
        if not relative_url:
            return ""
        
        # Remove leading slash if present
        if relative_url.startswith('/'):
            relative_url = relative_url[1:]
        
        # Create the full URL in the format specified with @ symbol
        full_url = f"@https://www.graana.com/_next/image/?url=https%3A%2F%2Fimages.graana.com%2F{relative_url}&w=1080&q=75"
        return full_url
    
    def process_property(self, property_data, property_links_dict):
        """Process individual property data"""
        try:
            # Extract basic property information
            property_id = property_data.get('id')
            price = property_data.get('price', '')
            property_type = property_data.get('type', '')
            subtype = property_data.get('subtype', '')
            area_size = property_data.get('size', '')
            area_unit = property_data.get('sizeUnit', '')
            custom_title = property_data.get('customTitle', '')
            beds = property_data.get('bed', '')
            baths = property_data.get('bath', '')
            
            # Extract area and city information
            area_name = ""
            city_name = ""
            if 'area' in property_data and property_data['area']:
                area_name = property_data['area'].get('name', '')
            if 'city' in property_data and property_data['city']:
                city_name = property_data['city'].get('name', '')
            
            # Create area name with city
            full_area_name = f"{area_name}, {city_name}" if area_name and city_name else area_name or city_name
            
            # Extract POC information
            poc_name = property_data.get('name', '')
            poc_number = ""  # As specified, this is blank for now
            
            # Process images
            images = []
            if 'propertyImages' in property_data:
                for img in property_data['propertyImages']:
                    if 'url' in img:
                        # Debug: print original URL
                        print(f"Debug: Original image URL: {img['url']}")
                        formatted_url = self.format_image_url(img['url'])
                        print(f"Debug: Formatted image URL: {formatted_url}")
                        images.append(formatted_url)
            
            # Get property link
            property_link = property_links_dict.get(property_id, "")
            
            return {
                "ID": property_id,
                "Price": price,
                "Type": property_type,
                "Subtype": subtype,
                "Area Size": area_size,
                "Area Unit": area_unit,
                "Custom Title": custom_title,
                "Beds": beds,
                "Baths": baths,
                "Area Name": full_area_name,
                "Images": images,
                "Name of POC": poc_name,
                "Number of POC": poc_number,
                "Link": property_link
            }
        except Exception as e:
            print(f"Error processing property {property_data.get('id', 'unknown')}: {e}")
            return None
    
    def scrape_page(self, city_data, page_num=1):
        """Scrape a single page of commercial rent listings"""
        print(f"Scraping {city_data} page {page_num}...")
        
        # Get page HTML
        html_content = self.get_page_data(city_data, page_num)
        if not html_content:
            return []
        
        # Extract __NEXT_DATA__
        next_data = self.extract_next_data(html_content)
        if not next_data:
            print(f"No __NEXT_DATA__ found on page {page_num}")
            return []
        
        # Debug: Print the structure of next_data (commented out for production)
        # print("Debug: Exploring JSON structure...")
        # self.debug_json_structure(next_data)
        
        # Extract properties from the JSON data
        properties = []
        try:
            # Try multiple possible paths to find properties
            props = None
            
            # Path 1: props.pageProps.properties (the correct path!)
            if 'props' in next_data and 'pageProps' in next_data['props']:
                page_props = next_data['props']['pageProps']
                # print(f"Debug: pageProps keys: {list(page_props.keys())}")
                
                if 'properties' in page_props:
                    props = page_props['properties']
                    print(f"Found {len(props)} properties in pageProps.properties")
                
                # Path 2: props.pageProps.initialData.data (fallback)
                if not props and 'initialData' in page_props:
                    initial_data = page_props['initialData']
                    print(f"Debug: initialData keys: {list(initial_data.keys())}")
                    
                    if 'data' in initial_data:
                        props = initial_data['data']
                        print(f"Debug: Found {len(props)} properties in initialData.data")
                
                # Path 3: props.pageProps.data (fallback)
                if not props and 'data' in page_props:
                    props = page_props['data']
                    print(f"Debug: Found {len(props)} properties in pageProps.data")
                
                # Path 4: props.pageProps.initialData (direct array fallback)
                if not props and 'initialData' in page_props and isinstance(page_props['initialData'], list):
                    props = page_props['initialData']
                    print(f"Debug: Found {len(props)} properties in pageProps.initialData (direct)")
            
            # Path 5: Try other possible structures
            if not props:
                print("Debug: Trying alternative paths...")
                for key in ['data', 'properties', 'results', 'items']:
                    if key in next_data:
                        print(f"Debug: Found key '{key}' in root")
                        if isinstance(next_data[key], list):
                            props = next_data[key]
                            print(f"Debug: Found {len(props)} items in root.{key}")
                            break
            
            if not props:
                print(f"No properties found in JSON data for page {page_num}")
                print("Debug: Saving full JSON structure for inspection...")
                with open('debug_next_data.json', 'w', encoding='utf-8') as f:
                    json.dump(next_data, f, indent=2, ensure_ascii=False)
                print("Debug: Full JSON saved to debug_next_data.json")
                return []
            
            # Extract property links from HTML
            property_links = self.extract_property_links(html_content)
            property_links_dict = {}
            
            # Create a proper mapping of property IDs to links
            for link_id, link_url in property_links:
                if link_id:
                    property_links_dict[link_id] = link_url
            
            # For properties without matched links, try to find by position as fallback
            unmatched_props = []
            for prop in props:
                prop_id = prop.get('id')
                if prop_id not in property_links_dict:
                    unmatched_props.append(prop)
            
            # Try to match unmatched properties with remaining links
            remaining_links = [url for link_id, url in property_links if link_id is None]
            for i, prop in enumerate(unmatched_props):
                if i < len(remaining_links):
                    property_links_dict[prop.get('id')] = remaining_links[i]
            
            # Process each property
            for prop in props:
                processed_property = self.process_property(prop, property_links_dict)
                if processed_property:
                    properties.append(processed_property)
            
        except Exception as e:
            print(f"Error extracting properties from page {page_num}: {e}")
            import traceback
            traceback.print_exc()
            return []
        
        print(f"Found {len(properties)} properties on {city_data} page {page_num}")
        return properties
    
    def scrape_city_pages(self, city_data):
        """Scrape all pages for a specific city"""
        print(f"Starting to scrape {city_data}...")
        
        # Get first page to determine total pages
        html_content = self.get_page_data(city_data, 1)
        if not html_content:
            print(f"Failed to get first page for {city_data}")
            return []
        
        total_pages = self.extract_total_pages(html_content)
        print(f"Found {total_pages} pages for {city_data}")
        
        city_properties = []
        
        # Scrape all pages for this city
        for page_num in range(1, total_pages + 1):
            try:
                page_properties = self.scrape_page(city_data, page_num)
                city_properties.extend(page_properties)
                time.sleep(1)  # Be respectful to the server
            except Exception as e:
                print(f"Error scraping {city_data} page {page_num}: {e}")
                continue
        
        print(f"Completed {city_data}: {len(city_properties)} properties")
        return city_properties
    
    def scrape_page_worker(self, city_data, page_num):
        """Worker function for multi-threading"""
        try:
            properties = self.scrape_page(city_data, page_num)
            with self.lock:
                self.all_properties.extend(properties)
            return f"{city_data} page {page_num}: {len(properties)} properties"
        except Exception as e:
            return f"Error in {city_data} page {page_num}: {e}"
    
    def scrape_all_cities_multi_threaded(self, max_workers=10):
        """Scrape all cities using multi-threading"""
        city_data_list = self.read_city_data()
        if not city_data_list:
            print("No city data found in Excel file")
            return []
        
        print(f"Found {len(city_data_list)} cities to scrape")
        
        # Create a list of all tasks (city, page) combinations
        tasks = []
        for city_data in city_data_list:
            # Get total pages for each city
            html_content = self.get_page_data(city_data, 1)
            if html_content:
                total_pages = self.extract_total_pages(html_content)
                print(f"{city_data}: {total_pages} pages")
                for page_num in range(1, total_pages + 1):
                    tasks.append((city_data, page_num))
            else:
                print(f"Failed to get first page for {city_data}")
        
        print(f"Total tasks: {len(tasks)}")
        
        # Execute tasks with multi-threading
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_task = {
                executor.submit(self.scrape_page_worker, city_data, page_num): (city_data, page_num)
                for city_data, page_num in tasks
            }
            
            # Process completed tasks
            completed = 0
            for future in as_completed(future_to_task):
                city_data, page_num = future_to_task[future]
                try:
                    result = future.result()
                    completed += 1
                    print(f"[{completed}/{len(tasks)}] {result}")
                except Exception as e:
                    print(f"Task failed for {city_data} page {page_num}: {e}")
        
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
    
    def save_to_json(self, data, filename="commercial_rent.json"):
        """Save scraped data to JSON file"""
        # Ensure Graana/Data directory exists
        data_dir = "Graana/Data"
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
        print(f"Starting Graana commercial rent scraper with multi-threading: {use_multi_threading}")
        
        if use_multi_threading:
            # Scrape all cities using multi-threading
            properties = self.scrape_all_cities_multi_threaded(max_workers)
        else:
            # Scrape cities sequentially
            city_data_list = self.read_city_data()
            properties = []
            for city_data in city_data_list:
                city_properties = self.scrape_city_pages(city_data)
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
    scraper = GraanaCommercialRentScraper()
    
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
