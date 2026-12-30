CXX      := g++
CXXFLAGS := -std=c++17 -Wall -Wextra -Werror -O2 -Iinclude $(shell pkg-config --cflags libcurl libcrypto)
LDFLAGS  := $(shell pkg-config --libs libcurl libcrypto)

TARGET   := bin/agentd
BUILD    := build
SRCS     := src/main.cpp \
            src/ipc_manager.cpp \
            src/http_client.cpp \
            src/control_executor.cpp \
            src/worker_telemetry.cpp \
            src/worker_events.cpp \
            src/worker_control.cpp
OBJS     := $(patsubst src/%.cpp,$(BUILD)/%.o,$(SRCS))
HDRS     := include/ipc_types.hpp \
            include/ipc_manager.hpp \
            include/http_client.hpp \
            include/control_executor.hpp \
            include/logger.hpp \
            include/workers.hpp

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(OBJS) | bin
	$(CXX) $(OBJS) -o $@ $(LDFLAGS)

$(BUILD)/%.o: src/%.cpp $(HDRS) | $(BUILD)
	$(CXX) $(CXXFLAGS) -c $< -o $@

bin:
	mkdir -p bin

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD) bin
