CXX      := g++
CXXFLAGS := -std=c++17 -Wall -Wextra -Werror -O2 -Iinclude
LDFLAGS  :=

TARGET   := bin/agentd
BUILD    := build
SRCS     := src/main.cpp \
            src/ipc_manager.cpp \
            src/worker_telemetry.cpp \
            src/worker_events.cpp \
            src/worker_control.cpp
OBJS     := $(patsubst src/%.cpp,$(BUILD)/%.o,$(SRCS))

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(OBJS) | bin
	$(CXX) $(OBJS) -o $@ $(LDFLAGS)

$(BUILD)/%.o: src/%.cpp include/ipc_types.hpp include/ipc_manager.hpp include/logger.hpp include/workers.hpp | $(BUILD)
	$(CXX) $(CXXFLAGS) -c $< -o $@

bin:
	mkdir -p bin

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD) bin
